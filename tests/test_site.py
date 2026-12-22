"""The website: its text agrees with its data, and its view agrees with the Python scores."""

import json
import re
import shutil
import subprocess

import numpy as np
import pandas as pd
import pytest

from conftest import ROOT
from vcmap.ratings import load_scores
from vcmap.reference import SECTORS
from vcmap.score import score

DOCS = ROOT / "docs"
PAGE = (DOCS / "index.html").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
INDEX = json.loads((DOCS / "data/index.json").read_text())
STORY = json.loads((DOCS / "data/story.json").read_text())
NDA = "covered by an NDA"


def figure(name: str) -> str:
    kind, _, rest = name.partition(":")
    if kind == "chains":
        return f"{INDEX['chains']:,}"
    if kind == "score":
        return str(INDEX["scores"][list(SECTORS).index(rest)][INDEX["dimensions"].index("Area of land use")])
    if kind == "topforeign":
        bought: dict[int, int] = {}
        for tier in STORY["t"]:
            for economy, value in tier["c"]:
                bought[economy] = bought.get(economy, 0) + value
        ranked = sorted(bought, key=bought.get, reverse=True)
        assert INDEX["economies"][ranked[0]][0] == "FRA"
        return INDEX["economies"][ranked[1]][1]
    if kind == "foreignall":
        bought, home = (sum(tier[k] for tier in STORY["t"]) for k in "vf")
        return f"{1 - home / bought:.0%}"
    number, _, sector = rest.partition(":")
    tier = STORY["t"][int(number) - 1]
    if kind == "inputs":
        return f"${tier['v'] / INDEX['scale']:.2f}"
    if kind == "foreign":
        return f"{1 - tier['f'] / tier['v']:.0%}"
    if kind == "share":
        [value] = [v for i, v, _ in tier["n"] if i >= 0 and list(SECTORS)[i] == sector]
        return f"{value / tier['v']:.0%}"
    raise AssertionError(name)


def test_every_figure_in_the_story_matches_the_data():
    checked = re.findall(r'data-check="([^"]+)">([^<]+)<', PAGE)
    assert len(checked) == 13
    assert checked == [(name, figure(name)) for name, _ in checked]
    # any other number in the story would be unchecked
    story = PAGE[PAGE.index('<div class="steps">') : PAGE.index('id="explore"')]
    text = re.sub(r"<[^>]+>", " ", re.sub(r"<b data-check.*?</b>", "", story))
    assert set(re.findall(r"\$?\d[\d.,%]*", text)) == {"80", "$1.00", "1.", "2.", "5,", "38", "0."}


def test_the_headline_holds():
    assert "Its direct suppliers are mostly in France" in PAGE and "By the third step, half comes from abroad" in PAGE
    first, _, third = (1 - tier["f"] / tier["v"] for tier in STORY["t"])
    assert first < 0.25 and 0.475 < third < 0.525


def test_readme_figures_match_the_data():
    row = " | ".join(figure(f"foreign:{t}") for t in (1, 2, 3))
    assert row in README


def test_the_nda_note_and_limits_are_stated():
    for text in (PAGE, README):
        assert NDA in text and "invented" in text
        assert "Potential materiality at sector level" in text


def test_nothing_is_loaded_from_elsewhere():
    loaded = re.findall(r'(?:src|<link[^>]*href)="([^"]+)"', PAGE)
    assert loaded and all(not address.startswith(("http", "//")) for address in loaded)
    for name in ("site.css", "chain.css", "site.js", "chain.js"):
        assert not re.search(r"https?://|@import", (DOCS / name).read_text(encoding="utf-8")), name


@pytest.mark.parametrize("name", ["chain.js", "chain.css"])
def test_site_and_report_use_the_same_view(name):
    assert (DOCS / name).read_bytes() == (ROOT / "src/vcmap/web" / name).read_bytes(), "run scripts/build_site.py"


def test_every_chain_adds_up():
    files = [f for f in (DOCS / "data").glob("???.json")]
    assert len(files) == 80
    total = 0
    for path in files:
        for chain in json.loads(path.read_text()):
            total += 1
            below = None
            for tier in chain["t"]:
                values = [v for _, v, _ in tier["n"]]
                assert abs(sum(values) - tier["v"]) <= 5
                assert abs(sum(home for *_, home in tier["n"]) - tier["f"]) <= 5
                assert 0 <= tier["f"] <= tier["v"]
                if below:
                    links = np.array(tier["l"]).reshape(len(tier["n"]), len(below["n"]))
                    assert np.abs(links.sum(axis=1) - values).max() <= 5
                below = tier
    assert total == INDEX["chains"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_javascript_scores_equal_the_python_scores():
    chains = [chain for code in ("DEU", "CHN", "SEN") for chain in json.loads((DOCS / f"data/{code}.json").read_text())]
    program = (
        "const VC=require(process.argv[1]);let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{"
        "const {index,chains}=JSON.parse(s);console.log(JSON.stringify(chains.map(c=>VC.measures(c,index)"
        ".map(m=>[m.cumulative,m.maximum,m.weighted,m.average]))))})"
    )
    run = subprocess.run(
        ["node", "-e", program, str(DOCS / "chain.js")],
        input=json.dumps({"index": INDEX, "chains": chains}),
        capture_output=True,
        text=True,
        check=True,
    )
    scores = load_scores()
    for chain, found in zip(chains, json.loads(run.stdout), strict=True):
        rows = [(list(SECTORS)[i], v / tier["v"]) for tier in chain["t"] for i, v, _ in tier["n"] if i >= 0]
        expected = score(pd.DataFrame(rows, columns=["sector", "share"]), scores)
        np.testing.assert_allclose(found, expected[["cumulative", "maximum", "weighted", "average"]], atol=1e-9)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_layout_copes_with_unusual_chains():
    """Long chains, an empty last tier and amounts that round to nothing give finite positions and scores."""
    first = {"v": 50000, "f": 20000, "n": [[0, 30000, 20000], [-1, 20000, 0]], "c": [], "p": []}
    later = {"v": 9, "f": 9, "n": [[1, 9, 9], [-1, 0, 0]], "l": [9, 0, 0, 0], "c": [], "p": []}
    empty = {"v": 0, "f": 0, "n": [[3, 0, 0], [-1, 0, 0]], "l": [0, 0, 0, 0], "c": [], "p": []}
    nothing = {"v": 0, "f": 0, "n": [[-1, 0, 0]], "l": [0, 0], "c": [], "p": []}
    chains = [{"e": "FRA", "s": "G", "t": t} for t in ([first], [first, later, empty, nothing], [first, *[later] * 5])]
    program = (
        "const VC=require(process.argv[1]);let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{"
        "const {index,chains}=JSON.parse(s);const out=[];for(const c of chains){const p=VC.sankey(c,index,340,420);"
        "for(const n of p.columns.flat())out.push(n.x,n.y,n.h);for(const r of p.ribbons)out.push(r.y0,r.y1,r.w);"
        "for(const m of VC.measures(c,index))out.push(m.weighted,m.average)}"
        "console.log(out.length,out.every(Number.isFinite))})"
    )
    run = subprocess.run(
        ["node", "-e", program, str(DOCS / "chain.js")],
        input=json.dumps({"index": INDEX, "chains": chains}),
        capture_output=True,
        text=True,
        check=True,
    )
    count, finite = run.stdout.split()
    assert int(count) > 100 and finite == "true"
