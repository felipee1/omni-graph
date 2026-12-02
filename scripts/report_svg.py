from html import escape
from typing import Any

INK, MUTED, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
CONDITION_COLORS = {"C0": "#257de0", "C1": "#f47230", "C2": "#00b894", "C3": "#6a4ce2",
                    "L0": "#257de0", "L2": "#00b894", "L3": "#6a4ce2",
                    "N0": "#257de0", "N1": "#f47230", "N2": "#00b894", "v2": "#6a4ce2"}
PART_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]
W, H, LEFT, RIGHT, TOP, BOTTOM = 760, 340, 64, 24, 48, 64


def nice_max(value: float) -> float:
    if value <= 0:
        return 1.0
    for power in range(-3, 10):
        for step in (1, 2, 2.5, 5):
            top = float(step * 10.0**power)
            if top >= value:
                return top
    return value


def fmt_value(value: float, kind: str) -> str:
    if kind == "pct":
        return f"{value * 100:.0f}%"
    if kind == "usd":
        return f"${value:.2f}"
    if kind == "count":
        return f"{value:.1f}"
    if kind == "int":
        return f"{value / 1000:.1f}k" if abs(value) >= 10_000 else f"{value:.0f}"
    return f"{value:.3f}" if abs(value) < 10 else f"{value:.0f}"


def frame(title: str, body: list[str], y_label: str, top: float, kind: str, legend: list[tuple[str, str]]) -> str:
    plot_h = H - TOP - BOTTOM
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="{escape(title)}" '
             f'font-family="system-ui, -apple-system, Segoe UI, sans-serif" font-size="12">',
             f'<rect width="{W}" height="{H}" fill="{SURFACE}"/>',
             f'<text x="{LEFT}" y="20" font-size="14" font-weight="600" fill="{INK}">{escape(title)}</text>']
    for i in range(6):
        value = top * i / 5
        y = TOP + plot_h - plot_h * i / 5
        parts.append(f'<line x1="{LEFT}" x2="{W - RIGHT}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1"/>')
        parts.append(f'<text x="{LEFT - 8}" y="{y + 4:.1f}" text-anchor="end" fill="{MUTED}">{fmt_value(value, kind)}</text>')
    parts.append(f'<text transform="translate(16 {TOP + plot_h / 2}) rotate(-90)" text-anchor="middle" fill="{MUTED}">{escape(y_label)}</text>')
    x = LEFT
    for name, color in legend:
        parts.append(f'<rect x="{x}" y="28" width="10" height="10" rx="2" fill="{color}"/><text x="{x + 14}" y="37" fill="{INK}">{escape(name)}</text>')
        x += 24 + 7 * len(name)
    return "".join(parts + body + ["</svg>"])


def empty(title: str, note: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} 120" role="img" aria-label="{escape(title)}" '
            f'font-family="system-ui, sans-serif" font-size="13"><rect width="{W}" height="120" fill="{SURFACE}"/>'
            f'<text x="{LEFT}" y="24" font-size="14" font-weight="600" fill="{INK}">{escape(title)}</text>'
            f'<text x="{LEFT}" y="70" fill="{MUTED}">{escape(note)}</text></svg>')


def grouped_bars(title: str, groups: list[str], series: list[str], values: dict[tuple[str, str], Any], kind: str, y_label: str,
                 colors: dict[str, str] | None = None) -> str:
    present = [v for v in values.values() if v is not None]
    if not present:
        return empty(title, "No data yet for this chart.")
    colors = colors or CONDITION_COLORS
    highs = [max(v[0], v[2] if v[2] is not None else v[0]) for v in present]
    top = 1.0 if kind == "pct" and max(highs) <= 1.0 else nice_max(max(highs) * 1.08)
    plot_h, plot_w = H - TOP - BOTTOM, W - LEFT - RIGHT
    group_w = plot_w / max(1, len(groups))
    bar_w = min(36.0, (group_w - 16) / max(1, len(series)) - 2)
    body = []
    for g, group in enumerate(groups):
        start = LEFT + g * group_w + (group_w - (bar_w + 2) * len(series)) / 2
        body.append(f'<text x="{LEFT + g * group_w + group_w / 2:.1f}" y="{H - BOTTOM + 18}" text-anchor="middle" fill="{INK}">{escape(group)}</text>')
        for s, name in enumerate(series):
            value = values.get((group, name))
            if value is None:
                continue
            mean, low, high = value
            height = plot_h * max(0.0, mean) / top
            x, y = start + s * (bar_w + 2), TOP + plot_h - height
            tip = f"{group} · {name}: {fmt_value(mean, kind)}" + (f" (95% CI {fmt_value(low, kind)}–{fmt_value(high, kind)})" if low is not None else "")
            if height >= 4:
                body.append(f'<g><title>{escape(tip)}</title><path d="M{x:.1f},{TOP + plot_h} V{y + 4:.1f} q0,-4 4,-4 h{bar_w - 8:.1f} '
                            f'q4,0 4,4 V{TOP + plot_h} Z" fill="{colors.get(name, "#257de0")}"/></g>')
            elif height > 0:
                body.append(f'<g><title>{escape(tip)}</title><rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{height:.1f}" '
                            f'fill="{colors.get(name, "#257de0")}"/></g>')
            if low is not None and high is not None:
                y1, y2 = TOP + plot_h - plot_h * low / top, TOP + plot_h - plot_h * high / top
                cx = x + bar_w / 2
                body.append(f'<path d="M{cx:.1f},{y1:.1f} V{y2:.1f} M{cx - 4:.1f},{y1:.1f} h8 M{cx - 4:.1f},{y2:.1f} h8" stroke="{INK}" stroke-width="1.2" fill="none"/>')
            label_y = min(y, TOP + plot_h - plot_h * (high if high is not None else mean) / top) - 4
            body.append(f'<text x="{x + bar_w / 2:.1f}" y="{label_y:.1f}" text-anchor="middle" font-size="11" fill="{INK}">{fmt_value(mean, kind)}</text>')
    return frame(title, body, y_label, top, kind, [(s, colors.get(s, "#257de0")) for s in series])


def lines(title: str, series: dict[str, list[tuple[int, float]]], kind: str, y_label: str, x_label: str,
          marks: dict[str, list[bool]] | None = None, colors: dict[str, str] | None = None) -> str:
    points = [p for pts in series.values() for p in pts]
    if not points:
        return empty(title, "No data yet for this chart.")
    top = nice_max(max(y for _, y in points) * 1.08)
    xs = sorted({x for x, _ in points})
    plot_h, plot_w = H - TOP - BOTTOM, W - LEFT - RIGHT
    span = (xs[-1] - xs[0]) or 1

    def px(x: float) -> float:
        return LEFT + 20 + (plot_w - 40) * (x - xs[0]) / span

    body = [f'<text x="{px(x):.1f}" y="{H - BOTTOM + 18}" text-anchor="middle" fill="{MUTED}">{x:g}</text>' for x in xs[:: max(1, len(xs) // 12)]]
    body.append(f'<text x="{LEFT + plot_w / 2}" y="{H - 14}" text-anchor="middle" fill="{MUTED}">{escape(x_label)}</text>')
    for name, pts in series.items():
        color = (colors or CONDITION_COLORS).get(name, "#257de0")
        path = " ".join(f"{'M' if i == 0 else 'L'}{px(x):.1f},{TOP + plot_h - plot_h * y / top:.1f}" for i, (x, y) in enumerate(pts))
        body.append(f'<path d="{path}" stroke="{color}" stroke-width="2" fill="none"/>')
        for i, (x, y) in enumerate(pts):
            filled = marks[name][i] if marks and name in marks and i < len(marks[name]) else True
            body.append(f'<g><title>{escape(f"{name} at {x:g}: {fmt_value(y, kind)}" + ("" if filled else " (task failed)"))}</title>'
                        f'<circle cx="{px(x):.1f}" cy="{TOP + plot_h - plot_h * y / top:.1f}" r="5" fill="{color if filled else SURFACE}" '
                        f'stroke="{color}" stroke-width="2"/></g>')
        if pts:
            x, y = pts[-1]
            body.append(f'<text x="{px(x) + 8:.1f}" y="{TOP + plot_h - plot_h * y / top + 4:.1f}" fill="{INK}" font-size="11">{escape(name)}</text>')
    return frame(title, body, y_label, top, kind, [(s, (colors or CONDITION_COLORS).get(s, "#257de0")) for s in series])


def stacked(title: str, bars: list[tuple[str, list[tuple[str, float]], str]], kind: str, y_label: str) -> str:
    if not bars:
        return empty(title, "No data yet for this chart.")
    top = nice_max(max(sum(v for _, v in parts) for _, parts, _ in bars) * 1.12)
    plot_h, plot_w = H - TOP - BOTTOM, W - LEFT - RIGHT
    slot = plot_w / len(bars)
    width = min(80.0, slot * 0.5)
    names = [p for p, _ in bars[0][1]]
    body = []
    for b, (label, parts, note) in enumerate(bars):
        x, base = LEFT + b * slot + (slot - width) / 2, float(TOP + plot_h)
        for i, (part, value) in enumerate(parts):
            height = plot_h * value / top
            if height <= 0:
                continue
            body.append(f'<g><title>{escape(f"{label} · {part}: {fmt_value(value, kind)}")}</title><rect x="{x:.1f}" y="{base - height + 1:.1f}" '
                        f'width="{width:.1f}" height="{max(0.0, height - 2):.1f}" fill="{PART_COLORS[i % len(PART_COLORS)]}"/></g>')
            base -= height
        total = sum(v for _, v in parts)
        body.append(f'<text x="{x + width / 2:.1f}" y="{base - 6:.1f}" text-anchor="middle" font-size="11" fill="{INK}">{fmt_value(total, kind)} {escape(note)}</text>')
        body.append(f'<text x="{x + width / 2:.1f}" y="{H - BOTTOM + 18}" text-anchor="middle" fill="{INK}">{escape(label)}</text>')
    return frame(title, body, y_label, top, kind, [(n, PART_COLORS[i % len(PART_COLORS)]) for i, n in enumerate(names)])
