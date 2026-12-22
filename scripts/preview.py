"""The moving picture in the README: the story chain as an SVG that animates itself."""

from __future__ import annotations

import random
from html import escape

HOME, ABROAD, INK, WATER, RIBBON = "#c98608", "#a8156c", "#0f2c40", "#e4eff3", "#a8c6d3"
WIDTH, HEIGHT, TOP, GAP, BAR = 1000, 480, 102, 21, 12
STEPS = ["The company", "Direct suppliers", "Their suppliers", "Third step"]


def preview_svg(chain: dict, index: dict) -> str:
    rng = random.Random(3)
    tiers = chain["t"]
    scale = (HEIGHT - TOP - 20 - GAP * 4) / max(t["v"] for t in tiers)
    middle = TOP + (HEIGHT - TOP - 20) / 2
    right = WIDTH - 40 - BAR

    def x(tier: int) -> float:
        return right - tier / len(tiers) * (right - 40)

    company = tiers[0]["v"] * scale
    columns = [[(middle - company / 2, company)]]
    for tier in tiers:
        y = middle - (tier["v"] * scale + GAP * (len(tier["n"]) - 1)) / 2 + GAP / 3
        column = []
        for _, value, _ in tier["n"]:
            column.append((y, value * scale))
            y += value * scale + GAP
        columns.append(column)

    ribbons, dots, bars = [], [], []
    for number, tier in enumerate(tiers, start=1):
        above, below = columns[number], columns[number - 1]
        links = tier.get("l") or [value for _, value, _ in tier["n"]]
        width = len(below)
        arriving = [sum(links[i * width + j] for i in range(len(above))) * scale for j in range(width)]
        enter = [y + (h - a) / 2 for (y, h), a in zip(below, arriving, strict=True)]
        x0, x1 = x(number) + BAR, x(number - 1)
        mid = (x0 + x1) / 2
        for i, (y0, _) in enumerate(above):
            _, value, home = tier["n"][i]
            for j in range(width):
                w = links[i * width + j] * scale
                if w <= 0:
                    continue
                y1 = enter[j]
                ribbons.append(
                    f'<path d="M{x0:.1f} {y0:.1f}C{mid:.1f} {y0:.1f} {mid:.1f} {y1:.1f} {x1:.1f} {y1:.1f}'
                    f"V{y1 + w:.1f}C{mid:.1f} {y1 + w:.1f} {mid:.1f} {y0 + w:.1f} {x0:.1f} {y0 + w:.1f}Z\"/>"
                )
                # one dot per 3 px of ribbon; the odd remainder is drawn by chance
                for _ in range(int(w / 3 + rng.random())):
                    off = rng.random() * w
                    colour = HOME if rng.random() < home / value else ABROAD
                    seconds = 3 + rng.random() * 2
                    dots.append(
                        f'<circle r="{1.6 + rng.random():.1f}" fill="{colour}"><animateMotion dur="{seconds:.2f}s" '
                        f'begin="-{rng.random() * seconds:.2f}s" repeatCount="indefinite" '
                        f'path="M{x0:.1f} {y0 + off:.1f}'
                        f'C{mid:.1f} {y0 + off:.1f} {mid:.1f} {y1 + off:.1f} {x1:.1f} {y1 + off:.1f}"/></circle>'
                    )
                y0 += w
                enter[j] += w
        for (y, h), (sector, value, home) in zip(above, tier["n"], strict=True):
            name = index["sectors"][sector][2] if sector >= 0 else "Other sectors"
            part = h * home / value
            bars.append(
                f'<rect x="{x(number):.1f}" y="{y:.1f}" width="{BAR}" height="{part:.1f}" fill="{HOME}"/>'
                f'<rect x="{x(number):.1f}" y="{y + part:.1f}" width="{BAR}" height="{h - part:.1f}" fill="{ABROAD}"/>'
                f'<text x="{x(number):.1f}" y="{y - 5:.1f}">{escape(name)}</text>'
            )
        foreign = round((tier["v"] - tier["f"]) / tier["v"] * 100)
        bars.append(
            f'<text x="{x(number):.1f}" y="62" class="h">{STEPS[number]}</text>'
            f'<text x="{x(number):.1f}" y="80" class="f">{foreign}% from abroad</text>'
        )
    y, h = columns[0][0]
    bars.append(
        f'<rect x="{right:.1f}" y="{y:.1f}" width="{BAR}" height="{h:.1f}" fill="{INK}"/>'
        f'<text x="{right + BAR:.1f}" y="62" class="h" text-anchor="end">{STEPS[0]}</text>'
        f'<text x="{right + BAR:.1f}" y="{y - 5:.1f}" text-anchor="end">French food producer</text>'
    )
    title = "Supplies flowing through three steps of suppliers to an invented French food company"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{title}">'
        "<style>text{font:14px Bahnschrift,'DIN Alternate','Roboto Condensed','Arial Narrow',sans-serif;"
        f"fill:{INK}}}.h{{font-size:17px;font-weight:600}}.f{{fill:{ABROAD};font-weight:600}}</style>"
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{WATER}"/>'
        f'<text x="40" y="32"><tspan fill="{HOME}">&#9679;</tspan> from France '
        f'<tspan fill="{ABROAD}" dx="10">&#9679;</tspan> from abroad</text>'
        f'<g fill="{RIBBON}" fill-opacity=".55">{"".join(ribbons)}</g>{"".join(dots)}{"".join(bars)}</svg>\n'
    )
