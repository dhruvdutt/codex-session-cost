"""Render anonymous cost.py --by-turn JSON as a self-contained SVG on stdout."""

import argparse
import json
import math
import sys
from decimal import ROUND_HALF_UP, Decimal
from xml.sax.saxutils import escape

MINT, PURPLE, GREY = "#6BE2C3", "#BCA8FF", "#A0B1C4"
WHITE, MUTED, INK = "#F4F8FE", "#B3C5D8", "#0E1C2C"


def money(amount):
    if 0 < amount < 0.00001:
        return "<$0.00001"
    precision = Decimal(".01" if amount >= 0.01 else ".00001")
    rounded = Decimal(str(amount)).quantize(precision, rounding=ROUND_HALF_UP)
    return f"${rounded:,f}"


def sample():
    values = [(0.22, 0), (0.5, 0.20), (0.45, 0.22), (0.25, 0)]
    return dict(
        estimated_standard_usd=1.84,
        main_usd=1.42,
        linked_workers_usd=0.42,
        turns=[dict(main_usd=m, workers_usd=w, usd=m + w) for m, w in values],
    )


def render(report, regional=False, demo=False):
    def read(row, key):
        value = row.get(key + "_if_regional", row.get(key)) if regional else row.get(key)
        if value is not None and (type(value) not in (float, int) or not 0 <= value < 1e9):
            raise ValueError("Invalid amount.")
        return value

    ambiguous = "usd_if_regional" in report
    total = read(report, "usd_if_regional" if regional and ambiguous else "estimated_standard_usd")
    if total is None or total <= 0:
        raise ValueError("No positive priced subtotal to plot.")
    rows = report["turns"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("No turn identifiers recorded. Use the session summary.")
    partial = bool(report.get("warnings") or report.get("unpriced_calls"))
    bars = []
    step = math.ceil(len(rows) / 6)
    for i in range(0, len(rows), step):
        group = rows[i : i + step]
        main = worker = 0.0
        for row in group:
            m = read(row, "main_usd") or 0.0
            w = read(row, "workers_usd") or 0.0
            main += m
            worker += w
            partial |= bool(
                row.get("partial") or row.get("unpriced_calls") or read(row, "usd") is None
            )
        title = f"Turn {i + 1}" if len(group) == 1 else f"Turns {i + 1}–{i + len(group)}"
        bars.append((title, [main, worker, 0.0]))
    other = read(report, "unattributed_usd") or 0.0
    if other:
        bars.append(("Unassigned", [0.0, 0.0, other]))
    summed = [sum(r[1][i] for r in bars) for i in range(3)]
    if not math.isclose(sum(summed), total, abs_tol=(len(rows) + 1) * 1.1e-8):
        raise ValueError("The turn breakdown does not match the session total.")
    bars.append(("Total", summed))
    # Favor round dollar intervals, leaving enough room above the highest bar.
    unit = 10 ** math.floor(math.log10(total / 4))
    interval = next(n * unit for n in (1, 2, 2.5, 5, 10) if n * unit >= total / 4 - 1e-14)
    ticks = math.ceil(total / interval - 1e-9)
    scale = 242 / max(total, interval * ticks)

    text = []
    put = text.append

    def label(x, y, value, size=18, color=WHITE, anchor="start", weight=500):
        put(
            f'<text x="{x:.2f}" y="{y:.2f}" fill="{color}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}">{escape(value)}</text>'
        )

    def rect(x, y, w, h, color, r=0):
        put(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{r}" fill="{color}"/>'
        )

    def line(x1, y1, x2, y2, stroke, dash=""):
        put(
            f'<path d="M{x1:.2f} {y1:.2f}L{x2:.2f} {y2:.2f}" stroke="{stroke}" stroke-width="1.5" {dash}/>'
        )

    title = "Priced subtotal" if partial else "Session estimate"
    sub = read(report, "linked_workers_usd")
    main_total = read(report, "main_usd")
    meta = f"{len(rows)} turn" + ("s" if len(rows) != 1 else "")
    if demo:
        meta += "   /   example"
    if ambiguous:
        meta += "   /   " + ("regional" if regional else "global")
    put(
        '<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="456" viewBox="0 0 1100 456" role="img" aria-labelledby="title desc">'
    )
    put(f'<title id="title">{title} {escape(money(total))}</title>')
    description = " · ".join(
        name + " " + (money(sum(values)) if sum(values) else "unavailable") for name, values in bars
    )
    put(f'<desc id="desc">{escape(description)}</desc>')
    rect(0, 0, 1100, 456, INK, 20)
    put('<g font-family="Inter, -apple-system, BlinkMacSystemFont, Arial, sans-serif">')
    label(38, 43, title.upper(), 15, MUTED, weight=650)
    label(36, 89, money(total), 40, weight=700)
    label(1058, 44, meta, 18, MUTED, "end")
    for x, c, name, num in [(446, MINT, "Main chat", main_total), (733, PURPLE, "Subagents", sub)]:
        rect(x, 68, 15, 15, c, 4)
        label(x + 25, 82, name, 19, MUTED)
        label(x + 142, 82, money(num) if num is not None else "—", 20, c, weight=700)
    line(36, 112, 1064, 112, "#30445A")
    base = 392
    gap = 932 / len(bars)
    width = min(128, gap * 0.68)
    for n in range(ticks + 1):
        y = base - interval * n * scale
        line(108, y, 1064, y, "#324559" if not n else "#22374A")
        label(93, y + 6, money(interval * n) if n else "$0", 15, MUTED, "end")
    cum = 0.0
    for idx, (name, values) in enumerate(bars):
        final = idx == len(bars) - 1
        x = 116 + gap * (idx + 0.5)
        amount = sum(values)
        y = base if final else base - cum * scale
        for value, c in zip(values, (MINT, PURPLE, GREY)):
            h = value * scale
            if h > 0:
                y -= h
                rect(x - width / 2, y, width, h, c, min(5, h / 4))
                if h > 21 and (sum(a > 0 for a in values) > 1):
                    label(x, y + h / 2 + 5, money(value), 15, INK, "middle", 650)
        if not final:
            line(x + width / 2, y, x + gap - width / 2, y, "#839BB1", 'stroke-dasharray="5 4"')
            cum += amount
        top = money(total) if final else "+" + money(amount) if amount else "—"
        label(x, y - 10, top, 20 if len(bars) <= 6 else 17, WHITE, "middle", 650)
        label(x, 427, name, 18 if len(bars) <= 6 else 15, WHITE if final else MUTED, "middle", 600)
    put("</g></svg>")
    return "\n".join(text) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--example", action="store_true", help="Use four synthetic turns")
    parser.add_argument(
        "--regional", action="store_true", help="Choose regional prices for ambiguous AWS calls"
    )
    args = parser.parse_args()
    try:
        report = sample() if args.example else json.load(sys.stdin)
        svg = render(report, args.regional, args.example)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
        raise SystemExit(
            "No chart. Provide cost.py --by-turn output with priced turns and a positive reconciled total."
        ) from None
    sys.stdout.buffer.write(svg.encode("utf-8"))


if __name__ == "__main__":
    main()
