"""Group stores into a handful of segments by volume and pattern of activity.

Method: k-means on standardised store measures (most on a log scale, extreme
values clipped). The number of segments is the one in the allowed range with
the best silhouette score. Segments are then described in plain words from
their own medians, so the descriptions always match the numbers.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score

# column -> (use log scale, wording when high, wording when low)
FEATURES = {
    "avg_monthly_dollars": (True, "high sales volume", "low sales volume"),
    "orders_per_month": (True, "frequent orders", "infrequent orders"),
    "dollars_per_order": (True, "large orders", "small orders"),
    "lines_per_order": (True, "many products on each order", "few products on each order"),
    "dollars_per_liter": (True, "a pricier product mix", "a cheaper product mix"),
    "summer_share": (False, "a strong summer peak", "little summer lift"),
    "holiday_share": (False, "a strong November-December peak", "little holiday lift"),
    "top_weekday_share": (False, "one fixed order day a week", "orders spread across the week"),
    "county_population": (True, "big-county locations", "small-county locations"),
}


def feature_matrix(profile: pd.DataFrame) -> np.ndarray:
    """Standardised feature matrix (rows follow `profile`)."""
    cols = []
    for name, (use_log, _, _) in FEATURES.items():
        x = profile[name].astype(float).to_numpy()
        if use_log:
            x = np.log10(np.clip(x, 1e-9, None))
        lo, hi = np.nanpercentile(x, [1, 99])
        x = np.clip(x, lo, hi)
        sd = x.std()
        cols.append((x - x.mean()) / sd if sd > 0 else np.zeros_like(x))
    return np.column_stack(cols)


def choose_k(X: np.ndarray, k_values=(4, 5, 6), seed: int = 0) -> tuple[int, dict]:
    """Pick the k with the best silhouette score. Returns (k, {k: score})."""
    scores = {}
    for k in k_values:
        if k >= len(X):
            continue
        labels = KMeans(n_clusters=k, n_init=10, random_state=seed).fit_predict(X)
        scores[int(k)] = float(silhouette_score(X, labels))
    best = max(scores, key=scores.get)
    return best, scores


def _phrase(value: float, kind: str) -> str:
    if kind == "money":
        return f"${value:,.0f}"
    return f"{value:,.1f}"


def segment_stores(profile: pd.DataFrame, k_values=(4, 5, 6), seed: int = 0) -> dict:
    """Cluster stores and describe each segment.

    `profile` is `mart_store_profile` (already filtered to the stores to
    classify, with no missing feature values). Returns a dict with:
      assignments  DataFrame store_no, segment (A = highest median volume)
      summary      DataFrame, one row per segment with medians and a sentence
      k, silhouette_by_k, stability_ari
    """
    profile = profile.dropna(subset=list(FEATURES)).reset_index(drop=True)
    X = feature_matrix(profile)
    k, scores = choose_k(X, k_values, seed)
    model = KMeans(n_clusters=k, n_init=20, random_state=seed).fit(X)
    raw = model.labels_

    # Stability: re-run with other random starts and compare the groupings.
    aris = []
    for other_seed in range(seed + 1, seed + 6):
        other = KMeans(n_clusters=k, n_init=20, random_state=other_seed).fit_predict(X)
        aris.append(float(adjusted_rand_score(raw, other)))

    df = profile.copy()
    df["_raw"] = raw
    order = (df.groupby("_raw")["avg_monthly_dollars"].median()
             .sort_values(ascending=False).index.tolist())
    letters = {raw_label: chr(ord("A") + i) for i, raw_label in enumerate(order)}
    df["segment"] = df["_raw"].map(letters)

    overall_dollars = df["avg_monthly_dollars"].sum()
    Xdf = pd.DataFrame(X, columns=list(FEATURES))
    Xdf["segment"] = df["segment"].to_numpy()
    z_medians = Xdf.groupby("segment").median()

    rows = []
    for seg, g in df.groupby("segment"):
        z = z_medians.loc[seg]
        # the two measures on which this segment differs most from all stores
        top = z.abs().sort_values(ascending=False).index[:2]
        traits = [FEATURES[f][1] if z[f] > 0 else FEATURES[f][2] for f in top]
        med = g[list(FEATURES)].median()
        sentence = (
            f"A typical store here orders about {_phrase(med['avg_monthly_dollars'], 'money')} a month "
            f"in {_phrase(med['orders_per_month'], 'num')} orders of about "
            f"{_phrase(med['dollars_per_order'], 'money')} each; compared with all stores it stands out for "
            f"{traits[0]} and {traits[1]}."
        )
        rows.append({
            "segment": seg,
            "name": (traits[0][0].upper() + traits[0][1:]) + ", " + traits[1],
            "stores": int(len(g)),
            "share_of_stores": float(len(g) / len(df)),
            "share_of_dollars": float(g["avg_monthly_dollars"].sum() / overall_dollars),
            "new_store_share": float((g["cohort"] == "new").mean()) if "cohort" in g else None,
            **{f"median_{f}": float(med[f]) for f in FEATURES},
            "description": sentence,
        })
    summary = pd.DataFrame(rows).sort_values("segment").reset_index(drop=True)
    return {
        "assignments": df[["store_no", "segment"]],
        "summary": summary,
        "k": int(k),
        "silhouette_by_k": scores,
        "stability_ari_min": float(min(aris)),
        "stability_ari_mean": float(np.mean(aris)),
        "n_stores": int(len(df)),
    }
