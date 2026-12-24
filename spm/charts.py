"""Small SVG chart builders (no plotting library needed).

Two forms cover the report: a line chart and a horizontal bar chart. Colours
are CSS classes (.s1, .s2, .s3 ...) defined once in the report's stylesheet,
so light and dark mode are handled in one place. Every data mark carries a
<title>, which browsers show as a hover tooltip.
"""
from __future__ import annotations

import math
from html import escape

FONT = 'font-family="system-ui, -apple-system, Segoe UI, sans-serif"'


def _nice_ticks(lo: float, hi: float, target: int = 5) -> list[float]:
    span = hi - lo
    if span <= 0:
        return [lo]
    raw = span / target
    mag = 10 ** math.floor(math.log10(raw))
    step = min((1, 2, 2.5, 5, 10), key=lambda m: abs(m * mag - raw)) * mag
    start = math.floor(lo / step) * step
    ticks, t = [], start
    while t <= hi + step * 1e-6:
        if t >= lo - step * 1e-6:
            ticks.append(round(t, 10))
        t += step
    return ticks


def line_chart(series: list[dict], *, x_label: str, y_label: str,
               y_format=lambda v: f"{v:,.0f}", x_ticks: list | None = None,
               reference: dict | None = None, y_min: float | None = 0.0,
               y_max: float | None = None, width: int = 720, height: int = 340,
               title: str = "") -> str:
    """series: [{"name", "cls", "points": [(x, y), ...]}].
    reference: {"value", "label"} draws a dashed horizontal line."""
    left, right, top, bottom = 56, 92, 16, 44
    pw, ph = width - left - right, height - top - bottom
    xs = [x for s in series for x, _ in s["points"]]
    ys = [y for s in series for _, y in s["points"]]
    if reference:
        ys.append(reference["value"])
    x0, x1 = min(xs), max(xs)
    lo = min(ys) if y_min is None else min(y_min, min(ys))
    hi = max(ys) if y_max is None else max(y_max, max(ys))
    ticks = _nice_ticks(lo, hi)
    lo, hi = min(lo, ticks[0]), max(hi, ticks[-1])
    if hi == lo:
        hi = lo + 1

    def sx(x):
        return left + (x - x0) / (x1 - x0 if x1 > x0 else 1) * pw

    def sy(y):
        return top + ph - (y - lo) / (hi - lo) * ph

    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}" '
           f'class="chart" {FONT}>']
    for t in ticks:
        out.append(f'<line class="grid" x1="{left}" x2="{left + pw}" y1="{sy(t):.1f}" y2="{sy(t):.1f}"/>')
        out.append(f'<text class="ink2 tick" x="{left - 8}" y="{sy(t) + 4:.1f}" text-anchor="end">{escape(y_format(t))}</text>')
    out.append(f'<line class="axis" x1="{left}" x2="{left + pw}" y1="{sy(lo):.1f}" y2="{sy(lo):.1f}"/>')
    for xt in (x_ticks or sorted(set(xs))):
        out.append(f'<text class="ink2 tick" x="{sx(xt):.1f}" y="{top + ph + 18}" text-anchor="middle">{escape(str(xt))}</text>')
    out.append(f'<text class="ink2 label" x="{left + pw / 2:.1f}" y="{height - 6}" text-anchor="middle">{escape(x_label)}</text>')
    out.append(f'<text class="ink2 label" x="14" y="{top + ph / 2:.1f}" text-anchor="middle" '
               f'transform="rotate(-90 14 {top + ph / 2:.1f})">{escape(y_label)}</text>')

    if reference:
        ry = sy(reference["value"])
        out.append(f'<line class="ref" x1="{left}" x2="{left + pw}" y1="{ry:.1f}" y2="{ry:.1f}"/>')
        out.append(f'<text class="ink2 tick" x="{left + pw - 4}" y="{ry - 6:.1f}" text-anchor="end">{escape(reference["label"])}</text>')

    ends = []
    for s in series:
        pts = sorted(s["points"])
        path = " ".join(f"{'M' if i == 0 else 'L'}{sx(x):.1f},{sy(y):.1f}" for i, (x, y) in enumerate(pts))
        out.append(f'<path class="line {s["cls"]}" d="{path}"/>')
        ex, ey = pts[-1]
        out.append(f'<circle class="dot {s["cls"]}" cx="{sx(ex):.1f}" cy="{sy(ey):.1f}" r="4.5"/>')
        ends.append((sy(ey), sx(ex), y_format(ey)))
        for x, y in pts:  # invisible, larger hover targets
            out.append(f'<circle class="hit" cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="8">'
                       f'<title>{escape(s["name"])} - {escape(x_label)} {x}: {escape(y_format(y))}</title></circle>')
    # end labels only where they do not collide with one another
    ends.sort()
    for i, (ey, ex, text) in enumerate(ends):
        near = any(abs(ey - other[0]) < 14 for j, other in enumerate(ends) if j != i)
        if not near:
            out.append(f'<text class="ink value" x="{ex + 10:.1f}" y="{ey + 4:.1f}">{escape(text)}</text>')
    out.append("</svg>")
    return "".join(out)


def hbar_chart(categories: list[str], series: list[dict], *,
               value_format=lambda v: f"{v:,.0f}", x_label: str = "",
               width: int = 720, title: str = "", label_width: int = 250) -> str:
    """Horizontal bars. series: [{"name", "cls", "values": [...]}] (one value
    per category). Bars start from a single zero baseline; the value is
    printed at the tip of each bar."""
    n_series = len(series)
    bar_h = 18 if n_series > 1 else 22
    gap_in, gap_out = 2, 18
    band = n_series * bar_h + (n_series - 1) * gap_in + gap_out
    top, bottom, right = 10, 34 if x_label else 14, 86
    left = label_width
    height = top + band * len(categories) + bottom
    pw = width - left - right
    vmax = max(max(s["values"]) for s in series) or 1.0

    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}" '
           f'class="chart" {FONT}>']
    for ci, cat in enumerate(categories):
        y_band = top + ci * band
        mid = y_band + (band - gap_out) / 2
        out.append(f'<text class="ink label" x="{left - 12}" y="{mid + 4:.1f}" text-anchor="end">{escape(cat)}</text>')
        for si, s in enumerate(series):
            v = s["values"][ci]
            w = max(v / vmax * pw, 0)
            y = y_band + si * (bar_h + gap_in)
            r = min(4, w)
            # square at the baseline, rounded at the data end
            d = (f"M{left},{y} h{w - r:.1f} a{r},{r} 0 0 1 {r},{r} v{bar_h - 2 * r} "
                 f"a{r},{r} 0 0 1 -{r},{r} h-{w - r:.1f} z")
            out.append(f'<path class="bar {s["cls"]}" d="{d}">'
                       f'<title>{escape(cat)} - {escape(s["name"])}: {escape(value_format(v))}</title></path>')
            out.append(f'<text class="ink value" x="{left + w + 6:.1f}" y="{y + bar_h / 2 + 4:.1f}">{escape(value_format(v))}</text>')
    base_y1 = top - 2
    base_y2 = top + band * len(categories) - gap_out + 2
    out.append(f'<line class="axis" x1="{left}" x2="{left}" y1="{base_y1}" y2="{base_y2}"/>')
    if x_label:
        out.append(f'<text class="ink2 label" x="{left + pw / 2:.1f}" y="{height - 8}" text-anchor="middle">{escape(x_label)}</text>')
    out.append("</svg>")
    return "".join(out)


def legend(items: list[tuple[str, str]]) -> str:
    """HTML legend: [(css class, name), ...]."""
    parts = [f'<span class="key"><span class="swatch {cls}"></span>{escape(name)}</span>'
             for cls, name in items]
    return f'<div class="legend">{"".join(parts)}</div>'
