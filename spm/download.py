"""Download the raw order lines from the state open-data portal.

The portal publishes the table once per calendar year plus a few smaller
filtered views. Each download is a zip of plain CSV parts. Every file is
converted to Parquet with all columns kept as text, so that typing and
rejection of bad rows happen later, in SQL, where they can be counted.
"""
from __future__ import annotations

import json
import shutil
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import requests

PORTAL = "https://data.iowa.gov"
DOWNLOAD_URL = PORTAL + "/api/dataset-download?path=datasets/{dataset_id}/rows.csv"
CATALOG_URL = PORTAL + "/catalog/dataset/{dataset_id}"

# Portal dataset ids for the yearly tables (calendar year -> id).
FULL_DATASETS = {year: 1249 + (year - 2012) for year in range(2012, 2027)}

# Small filtered views of the same table (each is one retail chain, all
# years). Together they are a real slice that is quick to download, which is
# what the smoke run needs.
SMOKE_DATASETS = {"view_a": 1088, "view_b": 1079, "view_c": 1085, "view_d": 1081}

USER_AGENT = "store-performance-mart/1.0 (python-requests; analytics portfolio project)"


def _download_zip(dataset_id: int, dest: Path, retries: int = 3) -> int:
    url = DOWNLOAD_URL.format(dataset_id=dataset_id)
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            with requests.get(url, stream=True, timeout=(30, 300),
                              headers={"User-Agent": USER_AGENT}) as resp:
                resp.raise_for_status()
                content_type = resp.headers.get("Content-Type", "")
                if "zip" not in content_type:
                    raise RuntimeError(
                        f"dataset {dataset_id}: expected a zip, got {content_type!r}")
                size = 0
                with open(dest, "wb") as fh:
                    for chunk in resp.iter_content(chunk_size=1 << 20):
                        fh.write(chunk)
                        size += len(chunk)
            with zipfile.ZipFile(dest) as zf:  # fails on a truncated download
                if not zf.namelist():
                    raise RuntimeError(f"dataset {dataset_id}: empty zip")
            return size
        except Exception as exc:  # noqa: BLE001 - retried, then re-raised
            last_error = exc
            dest.unlink(missing_ok=True)
            time.sleep(5 * attempt)
    raise RuntimeError(f"download failed for dataset {dataset_id}: {last_error}")


def fetch_dataset(dataset_id: int, label: str, data_dir: Path) -> dict:
    """Download one dataset and convert it to Parquet. Returns a manifest entry."""
    parquet_dir = data_dir / "parquet"
    parquet_dir.mkdir(parents=True, exist_ok=True)
    parquet_path = parquet_dir / f"sales_{dataset_id}.parquet"
    entry_path = parquet_dir / f"sales_{dataset_id}.json"
    if parquet_path.exists() and entry_path.exists():
        entry = json.loads(entry_path.read_text())
        entry["cached"] = True
        return entry

    work = data_dir / "tmp" / str(dataset_id)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    started = time.time()
    zip_path = work / "rows.zip"
    zip_bytes = _download_zip(dataset_id, zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        members = [m for m in zf.namelist() if m.lower().endswith(".csv")]
        zf.extractall(work, members=members)
    zip_path.unlink()

    tmp_parquet = parquet_path.with_suffix(".parquet.part")
    con = duckdb.connect()
    con.execute("SET threads TO 2")
    con.execute("SET enable_progress_bar = false")
    glob = (work / "*.csv").as_posix()
    con.execute(
        f"""
        COPY (
            SELECT *, {dataset_id} AS source_dataset_id
            FROM read_csv('{glob}', header = true, all_varchar = true,
                          union_by_name = true)
        ) TO '{tmp_parquet.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
        """
    )
    rows = con.execute(
        f"SELECT count(*) FROM read_parquet('{tmp_parquet.as_posix()}')").fetchone()[0]
    con.close()
    tmp_parquet.replace(parquet_path)
    shutil.rmtree(work)

    entry = {
        "dataset_id": dataset_id,
        "label": str(label),
        "source_url": DOWNLOAD_URL.format(dataset_id=dataset_id),
        "catalog_url": CATALOG_URL.format(dataset_id=dataset_id),
        "zip_bytes": zip_bytes,
        "csv_parts": len(members),
        "rows": rows,
        "downloaded_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "seconds": round(time.time() - started, 1),
        "cached": False,
    }
    entry_path.write_text(json.dumps(entry, indent=2))
    return entry


def fetch_all(datasets: dict, data_dir: Path, workers: int = 3, log=print) -> list[dict]:
    """Download every dataset in `datasets` (label -> portal id)."""
    data_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch_dataset, ds_id, label, data_dir): label
                   for label, ds_id in datasets.items()}
        for fut in as_completed(futures):
            entry = fut.result()
            state = "cached" if entry["cached"] else f"{entry['seconds']}s"
            log(f"  [{entry['label']}] dataset {entry['dataset_id']}: "
                f"{entry['rows']:,} rows ({state})")
            entries.append(entry)
    entries.sort(key=lambda e: e["dataset_id"])
    (data_dir / "manifest.json").write_text(json.dumps(entries, indent=2))
    return entries
