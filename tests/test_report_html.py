"""HTML dashboard: self-contained, embedded data, safe escaping, size cap."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_report_excel import make_result, make_tiny_result
from vcmap import report_html
from vcmap.report_html import PLACEHOLDER, TEMPLATE_PATH, build_payload, write_html
from vcmap.schemas import DIMENSIONS

DATA_RE = re.compile(r'<script id="vcmap-data" type="application/json">(.*?)</script>', re.S)


def embedded(html: str) -> dict:
    match = DATA_RE.search(html)
    assert match, "embedded data script not found"
    return json.loads(match.group(1))


@pytest.fixture
def six_assets_html(tmp_path: Path) -> str:
    path = write_html(make_result(6), tmp_path / "dash.html")
    return path.read_text(encoding="utf-8")


def test_returns_path_and_creates_parent(tmp_path: Path):
    target = tmp_path / "a" / "b" / "dashboard.html"
    assert write_html(make_tiny_result(), target) == target
    assert target.is_file()


def test_template_ships_with_one_placeholder():
    text = TEMPLATE_PATH.read_text(encoding="utf-8")
    assert text.count(PLACEHOLDER) == 1
    assert TEMPLATE_PATH.parent.name == "templates"
    assert TEMPLATE_PATH.parent.parent.name == "vcmap"


def test_placeholder_is_replaced(six_assets_html: str):
    assert PLACEHOLDER not in six_assets_html


def test_template_without_placeholder_is_an_error(tmp_path: Path, monkeypatch):
    bad = tmp_path / "bad.html"
    bad.write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(report_html, "TEMPLATE_PATH", bad)
    with pytest.raises(ValueError, match="__DATA__"):
        write_html(make_tiny_result(), tmp_path / "out.html")


def test_no_external_references(six_assets_html: str):
    html = six_assets_html
    for attr in re.findall(
        r"""\b(?:src|href|action|data|poster)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", html, re.I
    ):
        assert "http" not in "".join(attr).lower(), attr
    assert not re.search(r"<link\b", html, re.I)
    assert not re.search(r"<script\b[^>]*\bsrc\s*=", html, re.I)
    assert not re.search(r"<img\b|<iframe\b|<object\b|<embed\b", html, re.I)
    assert "@import" not in html
    assert not re.search(r"url\(", html, re.I)
    assert "cdn" not in html.lower()
    assert "fetch(" not in html and "XMLHttpRequest" not in html and "import(" not in html
    # the only web addresses are the citations, written as plain text
    urls = [u.rstrip(".") for u in re.findall(r"https?://[^\s<,]+", html)]
    assert urls == ["http://oe.cd/icio", "https://encorenature.org", "https://doi.org/10.34892/dz3x-y059"]


def test_embedded_json_has_every_asset(six_assets_html: str):
    data = embedded(six_assets_html)
    assert [a["id"] for a in data["assets"]] == [f"EX{i:02d}" for i in range(1, 7)]
    assert data["meta"]["n_assets"] == 6
    assert data["meta"]["year"] == 2022
    assert data["meta"]["tiers"] == 3
    assert [d["key"] for d in data["dimensions"]] == list(DIMENSIONS)
    for asset in data["assets"]:
        assert len(asset["tiers"]) == 12
        assert len(asset["coverage"]) == 3
        for measure in ("cumulative", "maximum", "weighted", "weighted_norm"):
            assert len(asset["scores"][measure]) == 38
        assert set(asset["totals"]) == {"pressure", "dependency"}
        assert asset["contributions"]


def test_embedded_values_match_the_result(tmp_path: Path):
    result = make_tiny_result()
    data = embedded(write_html(result, tmp_path / "t.html").read_text(encoding="utf-8"))
    (asset,) = data["assets"]
    i = DIMENSIONS.index("disturbances")
    assert asset["scores"]["cumulative"][i] == 12
    assert asset["scores"]["maximum"][i] == 5
    assert asset["scores"]["weighted"][i] == pytest.approx(4.0)
    assert asset["scores"]["weighted_norm"][i] == pytest.approx(4.0 / 1.4)
    assert asset["totals"]["pressure"]["cumulative"] == 21
    assert asset["totals"]["pressure"]["weighted"] == pytest.approx(7.3)
    assert asset["totals"]["dependency"]["maximum"] == 4
    assert asset["captured_share_sum"] == pytest.approx(1.4)
    assert asset["coverage"] == pytest.approx([0.8, 0.6])
    assert [t["sector"] for t in asset["tiers"]] == ["G", "K", "G", "A01"]
    assert asset["tiers"][1]["cum_share"] == pytest.approx(0.8)
    assert [c["sector"] for c in asset["contributions"]] == ["G", "K", "A01"]
    assert sum(c["share_norm"] for c in asset["contributions"]) == pytest.approx(1.0)
    assert asset["weight"] == 12.5
    assert asset["sector_name"].startswith("Manufacture of food products")


def test_missing_weight_is_null_and_json_is_strict(tmp_path: Path):
    text = write_html(make_result(2), tmp_path / "w.html").read_text(encoding="utf-8")
    raw = DATA_RE.search(text).group(1)
    data = json.loads(raw, parse_constant=lambda c: pytest.fail(f"non-standard constant {c}"))
    assert [a["weight"] for a in data["assets"]] == [1.0, None]


def test_hostile_text_cannot_break_out_of_the_script(tmp_path: Path):
    nasty = ["</script><b>x</b>", "<!-- not a comment", "a & b", "line sep", "quote \" and ' and \\"]
    result = make_tiny_result(nasty)
    result.assets.loc[0, "asset_name"] = "</script><img src=x>"
    html = write_html(result, tmp_path / "n.html").read_text(encoding="utf-8")
    assert html.count("</script>") == 2  # the data block and the code block, nothing injected
    assert "<img src=x>" not in html
    data = embedded(html)
    assert data["warnings"] == nasty
    assert data["assets"][0]["name"] == "</script><img src=x>"


def test_embed_json_has_no_raw_angle_brackets_or_ampersands():
    text = report_html.embed_json({"k": "</script> <!-- & >"})
    assert "<" not in text and ">" not in text and "&" not in text
    assert json.loads(text) == {"k": "</script> <!-- & >"}


def test_size_cap_for_six_assets(six_assets_html: str):
    assert len(six_assets_html.encode("utf-8")) < 1_000_000


def test_page_features(six_assets_html: str):
    html = six_assets_html
    assert 'id="asset-select"' in html
    assert "prefers-color-scheme: dark" in html
    assert 'name="viewport"' in html
    assert "potential materiality at sector level per unit of output" in html
    assert "N/A and ND count as 0" in html
    assert "OECD (2025) OECD Inter-Country Input-Output Database, http://oe.cd/icio" in html
    assert "CC BY-SA 4.0" in html
    assert "https://encorenature.org" in html
    for word in ("Pressures", "Dependencies", "Weighted (normalised)", "Maximum", "Cumulative", "Warnings"):
        assert word in html


def test_chart_is_built_as_inline_svg_by_script(six_assets_html: str):
    assert "<svg" in six_assets_html  # inside the script that builds the charts
    assert "chart-pressure" in six_assets_html and "chart-dependency" in six_assets_html


def test_payload_for_asset_without_tier_rows(tmp_path: Path):
    result = make_tiny_result()
    result.tiers = result.tiers.iloc[0:0]
    result.chain = result.chain.iloc[0:0]
    result.contributions = result.contributions.iloc[0:0]
    payload = build_payload(result)
    assert payload["assets"][0]["tiers"] == []
    assert payload["assets"][0]["contributions"] == []
    text = write_html(result, tmp_path / "e.html").read_text(encoding="utf-8")
    assert embedded(text)["assets"][0]["tiers"] == []


def test_selection_and_scope_text_in_meta(tmp_path: Path):
    from vcmap.schemas import RunConfig

    cfg = RunConfig(year=2018, tiers=3, selection="cum_threshold", cum_threshold=0.8, scope="domestic")
    meta = embedded(write_html(make_result(1, cfg=cfg), tmp_path / "m.html").read_text(encoding="utf-8"))["meta"]
    assert meta["selection"] == "sectors up to 80% of each tier"
    assert meta["scope"] == "domestic suppliers only"
    assert meta["year"] == 2018


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_page_script_parses(six_assets_html: str, tmp_path: Path):
    scripts = re.findall(r"<script>(.*?)</script>", six_assets_html, re.S)
    assert len(scripts) == 1
    js = tmp_path / "page.js"
    js.write_text(scripts[0], encoding="utf-8")
    done = subprocess.run(["node", "--check", str(js)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
