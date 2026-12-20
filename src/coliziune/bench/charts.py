"""Slide-ready grouped bar charts as plain SVG, with no plotting dependency.

16:9 canvas, one value axis from 0 to 1, a legend for the series and the value on each bar. Series take
the first categorical slots of a validated palette in a fixed order, so a model keeps its color in
every chart. Output is deterministic: the same numbers give the same file.
"""

from dataclasses import dataclass
from html import escape

WIDTH, HEIGHT = 960, 540
SERIES_COLORS = ("#257de0", "#f47230", "#00b894")
"""Categorical slots 1-3 of the reference palette (validated for adjacent and all pairs on white)."""
TEXT, TEXT_2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
FONT = "Segoe UI, Helvetica, Arial, sans-serif"


@dataclass(frozen=True)
class Bar:
    series: str
    value: float | None
    low: float | None = None
    high: float | None = None


@dataclass(frozen=True)
class Group:
    label: str
    bars: list[Bar]


def _fmt(value: float, percent: bool) -> str:
    return f"{value * 100:.0f}%" if percent else f"{value:.2f}"


def grouped_bars(groups: list[Group], title: str, subtitle: str = "", percent: bool = False) -> str:
    series = list(dict.fromkeys(bar.series for group in groups for bar in group.bars))
    color = {name: SERIES_COLORS[i % len(SERIES_COLORS)] for i, name in enumerate(series)}
    left, right, top, bottom = 80, 40, 130, 70
    plot_w, plot_h = WIDTH - left - right, HEIGHT - top - bottom
    base = top + plot_h

    def y(value: float) -> float:
        return base - max(0.0, min(1.0, value)) * plot_h

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" '
        f'height="{HEIGHT}" font-family="{FONT}" role="img" aria-label="{escape(title)}">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{SURFACE}"/>',
        f'<text x="{left}" y="44" font-size="24" font-weight="600" fill="{TEXT}">{escape(title)}</text>',
    ]
    if subtitle:
        parts.append(f'<text x="{left}" y="72" font-size="15" fill="{TEXT_2}">{escape(subtitle)}</text>')
    legend_x = left
    for name in series:
        parts.append(f'<rect x="{legend_x}" y="94" width="14" height="14" rx="3" fill="{color[name]}"/>')
        parts.append(f'<text x="{legend_x + 20}" y="106" font-size="15" fill="{TEXT}">{escape(name)}</text>')
        legend_x += 20 + 8.5 * len(name) + 36
    for step in range(5):
        value = step / 4
        parts.append(
            f'<line x1="{left}" x2="{WIDTH - right}" y1="{y(value):.1f}" y2="{y(value):.1f}" '
            f'stroke="{GRID if step else TEXT_2}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{left - 10}" y="{y(value) + 5:.1f}" font-size="13" fill="{TEXT_2}" '
            f'text-anchor="end">{_fmt(value, percent)}</text>'
        )

    group_w = plot_w / max(1, len(groups))
    bar_w = min(72.0, group_w * 0.7 / max(1, len(series)))
    gap = 2
    for index, group in enumerate(groups):
        center = left + group_w * (index + 0.5)
        start = center - (bar_w * len(series) + gap * (len(series) - 1)) / 2
        parts.append(
            f'<text x="{center:.1f}" y="{base + 30}" font-size="17" fill="{TEXT}" '
            f'text-anchor="middle">{escape(group.label)}</text>'
        )
        for position, name in enumerate(series):
            bar = next((b for b in group.bars if b.series == name), None)
            x = start + position * (bar_w + gap)
            if bar is None or bar.value is None:
                parts.append(
                    f'<text x="{x + bar_w / 2:.1f}" y="{base - 8}" font-size="13" fill="{TEXT_2}" '
                    'text-anchor="middle">n/a</text>'
                )
                continue
            height = base - y(bar.value)
            parts.append(
                _rounded_top(x, y(bar.value), bar_w, height, color[name], escape(f"{name} {group.label}"))
            )
            label_y = y(bar.value)
            if bar.low is not None and bar.high is not None:
                cx = x + bar_w / 2
                parts.append(
                    f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{y(bar.low):.1f}" y2="{y(bar.high):.1f}" '
                    f'stroke="{TEXT}" stroke-width="2"/>'
                )
                for end in (bar.low, bar.high):
                    parts.append(
                        f'<line x1="{cx - 6:.1f}" x2="{cx + 6:.1f}" y1="{y(end):.1f}" y2="{y(end):.1f}" '
                        f'stroke="{TEXT}" stroke-width="2"/>'
                    )
                label_y = min(label_y, y(bar.high))
            parts.append(
                f'<text x="{x + bar_w / 2:.1f}" y="{label_y - 8:.1f}" font-size="15" font-weight="600" '
                f'fill="{TEXT}" text-anchor="middle">{_fmt(bar.value, percent)}</text>'
            )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def _rounded_top(x: float, top: float, width: float, height: float, fill: str, label: str) -> str:
    """A bar anchored to the baseline with 4 px rounded top corners."""
    if height <= 0:
        return (
            f'<line x1="{x:.1f}" x2="{x + width:.1f}" y1="{top:.1f}" y2="{top:.1f}" '
            f'stroke="{fill}" stroke-width="2"/>'
        )
    r = min(4.0, height, width / 2)
    bottom = top + height
    path = (
        f"M{x:.1f},{bottom:.1f} V{top + r:.1f} Q{x:.1f},{top:.1f} {x + r:.1f},{top:.1f} "
        f"H{x + width - r:.1f} Q{x + width:.1f},{top:.1f} {x + width:.1f},{top + r:.1f} V{bottom:.1f} Z"
    )
    return f'<path d="{path}" fill="{fill}"><title>{label}</title></path>'
