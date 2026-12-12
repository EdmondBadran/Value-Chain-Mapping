"""Tests for vcmap.icio. They use tests/fixtures/icio_tiny.csv, never the real ICIO files.

The fixture has the real layout, shrunk: 3 areas (AAA, BBB, CN1) x 4 sectors (A01, C20, G, K) = 12
industries in the order AAA_A01 .. CN1_K, then the final-demand columns AAA_HFCE, AAA_GFCF, BBB_HFCE,
BBB_GFCF (the split area CN1 has none, as in the real file), then OUT. Below the industries come the
rows TLS, VA and OUT. CN1_K has zero output, and its row and column of flows are zero.

Industry index: 0 AAA_A01, 1 AAA_C20, 2 AAA_G, 3 AAA_K, 4 BBB_A01, 5 BBB_C20, 6 BBB_G, 7 BBB_K,
8 CN1_A01, 9 CN1_C20, 10 CN1_G, 11 CN1_K.
Output x (the OUT row) = [8, 16, 8, 8, 16, 16, 16, 4, 4, 8, 16, 0].
"""

from __future__ import annotations

import functools
import http.server
import shutil
import threading
from pathlib import Path

import numpy as np
import pytest

from conftest import FIXTURES
from vcmap import icio
from vcmap.icio import cache_dir_for, cache_path, fetch_icio, icio_path, load_icio, read_icio
from vcmap.schemas import RunConfig

TINY = FIXTURES / "icio_tiny.csv"
X = [8, 16, 8, 8, 16, 16, 16, 4, 4, 8, 16, 0]
LABELS = [f"{a}_{s}" for a in ("AAA", "BBB", "CN1") for s in ("A01", "C20", "G", "K")]


def variant(tmp_path: Path, edit, name: str = "variant.csv") -> Path:
    """Write a copy of the fixture whose text is changed by `edit(lines) -> lines`."""
    lines = TINY.read_text().splitlines()
    path = tmp_path / name
    path.write_text("\n".join(edit(lines)) + "\n")
    return path


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "icio"
    folder.mkdir()
    shutil.copy(TINY, folder / "2022.csv")
    return folder


@pytest.fixture
def cfg(data_dir: Path, tmp_path: Path) -> RunConfig:
    return RunConfig(year=2022, icio_dir=data_dir, cache_dir=tmp_path / "cache")


# --------------------------------------------------------------------------------------
# read_icio
# --------------------------------------------------------------------------------------


def test_read_icio_layout():
    t = read_icio(TINY, 2022)
    assert t.year == 2022
    assert t.labels == LABELS
    assert t.areas == ["AAA"] * 4 + ["BBB"] * 4 + ["CN1"] * 4
    assert t.sectors == ["A01", "C20", "G", "K"] * 3
    assert t.Z.shape == (12, 12) and t.Z.dtype == np.float64 and t.Z.flags.c_contiguous
    assert t.x.shape == (12,) and t.x.dtype == np.float64
    # x is the OUT row restricted to the industry columns
    np.testing.assert_array_equal(t.x, X)


def test_read_icio_flows_are_the_industry_block():
    t = read_icio(TINY, 2022)
    # rows are suppliers, columns are users: AAA_A01 supplies 1 to AAA_A01 and 2 to AAA_C20
    np.testing.assert_array_equal(t.Z[0, :3], [1, 2, 0])
    # inputs to AAA_G (column 2), by supplier index 0..11
    np.testing.assert_array_equal(t.Z[:, 2], [0, 1, 1, 1, 1, 0, 2, 0, 0, 0, 1, 0])
    # nothing from the TLS/VA/OUT rows or the final-demand columns leaks in
    assert t.Z.sum() == 63  # the 12 column sums 3+9+7+3+8+6+6+3+0+6+12+0
    # CN1_K: zero output, zero flows in its column and its row
    assert t.x[11] == 0 and t.Z[:, 11].sum() == 0 and t.Z[11, :].sum() == 0


def test_read_icio_blank_cells_count_as_zero(tmp_path):
    def edit(lines):
        cells = lines[1].split(",")  # first industry row
        cells[2] = ""  # AAA_A01 -> AAA_C20 was 2
        lines[1] = ",".join(cells)
        cells = lines[-1].split(",")  # OUT row
        cells[1] = ""  # output of AAA_A01
        lines[-1] = ",".join(cells)
        return lines

    t = read_icio(variant(tmp_path, edit), 2022)
    assert t.Z[0, 1] == 0.0
    assert t.x[0] == 0.0
    assert not np.isnan(t.Z).any() and not np.isnan(t.x).any()


def test_read_icio_accepts_quoted_labels(tmp_path):
    def edit(lines):
        return ['"' + ln.split(",", 1)[0] + '",' + ln.split(",", 1)[1] for ln in lines]

    plain = read_icio(TINY, 2022)
    quoted = read_icio(variant(tmp_path, edit), 2022)
    assert quoted.labels == plain.labels
    np.testing.assert_array_equal(quoted.Z, plain.Z)


def test_read_icio_is_not_tied_to_the_real_size(tmp_path):
    # drop the last area (CN1): 8 industries, and the header and rows shrink together
    def edit(lines):
        out = []
        for ln in lines:
            cells = ln.split(",")
            if cells[0].startswith("CN1_"):
                continue
            head, ind, tail = cells[:1], cells[1:13], cells[13:]
            out.append(",".join(head + ind[:8] + tail))
        return out

    t = read_icio(variant(tmp_path, edit), 2022)
    assert t.labels == LABELS[:8]
    assert t.Z.shape == (8, 8)
    np.testing.assert_array_equal(t.x, X[:8])


def test_read_icio_column_order_must_match_row_order(tmp_path):
    def edit(lines):
        cells = lines[0].split(",")
        cells[1], cells[2] = cells[2], cells[1]  # swap AAA_A01 and AAA_C20 in the header only
        lines[0] = ",".join(cells)
        return lines

    with pytest.raises(ValueError, match="column order differs from row order"):
        read_icio(variant(tmp_path, edit), 2022)


def test_read_icio_header_shorter_than_rows(tmp_path):
    def edit(lines):
        cells = lines[0].split(",")
        lines[0] = ",".join(cells[:10])
        return lines

    with pytest.raises(ValueError, match="column order differs"):
        read_icio(variant(tmp_path, edit), 2022)


@pytest.mark.parametrize("missing", ["TLS", "VA", "OUT"])
def test_read_icio_needs_tls_va_out_rows(tmp_path, missing):
    def edit(lines):
        return [ln for ln in lines if not ln.startswith(missing + ",")]

    with pytest.raises(ValueError, match="TLS|VA|OUT"):
        read_icio(variant(tmp_path, edit), 2022)


def test_read_icio_no_summary_rows_at_all(tmp_path):
    def edit(lines):
        return [ln for ln in lines if ln.split(",")[0] not in ("TLS", "VA", "OUT")]

    with pytest.raises(ValueError, match="no TLS, VA or OUT row"):
        read_icio(variant(tmp_path, edit), 2022)


def test_read_icio_rejects_duplicate_and_malformed_labels(tmp_path):
    def dup(lines):
        lines[2] = lines[2].replace("AAA_C20", "AAA_A01", 1)
        return lines

    def bad_label(lines):
        lines[1] = lines[1].replace("AAA_A01", "AAAA01", 1)
        lines[0] = lines[0].replace("AAA_A01", "AAAA01", 1)
        return lines

    with pytest.raises(ValueError, match="duplicate industry label"):
        read_icio(variant(tmp_path, dup, "dup.csv"), 2022)
    with pytest.raises(ValueError, match="AREA_SECTOR"):
        read_icio(variant(tmp_path, bad_label, "bad.csv"), 2022)


def test_read_icio_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_icio(tmp_path / "nope.csv", 2022)


# --------------------------------------------------------------------------------------
# icio_path and fetch_icio
# --------------------------------------------------------------------------------------


def test_icio_path_prefers_plain_year_name(tmp_path):
    (tmp_path / "2022.csv").write_text("x")
    (tmp_path / "ICIO2025_2022.csv").write_text("x")
    assert icio_path(2022, tmp_path) == tmp_path / "2022.csv"


def test_icio_path_accepts_names_containing_the_year(tmp_path):
    (tmp_path / "ICIO2025_2021.csv").write_text("x")
    (tmp_path / "ICIO2025_2022.CSV").write_text("x")
    (tmp_path / "ICIO2025_2020.zip").write_text("x")
    assert icio_path(2022, tmp_path) == tmp_path / "ICIO2025_2022.CSV"
    # a zip is not read, and the 2025 in "ICIO2025_2022" is the edition, not the year of the table
    with pytest.raises(FileNotFoundError):
        icio_path(2020, tmp_path)
    with pytest.raises(FileNotFoundError):
        icio_path(2025, tmp_path)


def test_icio_path_missing_names_the_oecd_page(tmp_path):
    with pytest.raises(FileNotFoundError, match=r"oe\.cd/icio") as err:
        icio_path(2022, tmp_path)
    assert "2022" in str(err.value)
    with pytest.raises(FileNotFoundError, match=r"oe\.cd/icio"):
        icio_path(2022, tmp_path / "absent")
    # the advice uses the command line option, not the config field names
    assert "--icio-dir" in str(err.value)
    assert "icio_dir" not in str(err.value)


def test_icio_path_ambiguous_names(tmp_path):
    (tmp_path / "ICIO_2022_a.csv").write_text("x")
    (tmp_path / "ICIO_2022_b.csv").write_text("x")
    with pytest.raises(ValueError, match="More than one"):
        icio_path(2022, tmp_path)


def test_fetch_icio_returns_local_file(cfg, data_dir):
    assert fetch_icio(2022, cfg) == data_dir / "2022.csv"


def test_fetch_icio_without_folder_or_template(tmp_path):
    with pytest.raises(FileNotFoundError, match=r"oe\.cd/icio") as err:
        fetch_icio(2022, RunConfig(year=2022, cache_dir=tmp_path))
    message = str(err.value)
    assert "--icio-dir <folder>" in message and "2022.csv" in message
    assert "icio_dir" not in message and "icio_url_template" not in message
    cfg = RunConfig(year=2022, icio_dir=tmp_path)
    with pytest.raises(FileNotFoundError, match=r"oe\.cd/icio"):
        fetch_icio(2022, cfg)


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture
def web(tmp_path):
    """A throw-away local web server; yields (served folder, base url)."""
    root = tmp_path / "www"
    root.mkdir()
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(root)))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield root, f"http://127.0.0.1:{httpd.server_port}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


def test_fetch_icio_downloads_when_missing(web, tmp_path):
    root, base = web
    shutil.copy(TINY, root / "icio_2022.csv")
    target = tmp_path / "downloads"
    cfg = RunConfig(year=2022, icio_dir=target, icio_url_template=base + "/icio_{year}.csv")
    got = fetch_icio(2022, cfg)
    assert got == target / "2022.csv"
    assert got.read_bytes() == TINY.read_bytes()
    assert [p.name for p in target.iterdir()] == ["2022.csv"]
    # now it is local, so a dead URL is not needed any more
    dead = RunConfig(year=2022, icio_dir=target, icio_url_template="http://127.0.0.1:9/{year}.csv")
    assert fetch_icio(2022, dead) == got


def test_fetch_icio_download_goes_to_cache_dir_without_icio_dir(web, tmp_path):
    root, base = web
    shutil.copy(TINY, root / "2022.csv")
    cfg = RunConfig(year=2022, cache_dir=tmp_path / "cache", icio_url_template=base + "/{year}.csv")
    assert fetch_icio(2022, cfg) == tmp_path / "cache" / "2022.csv"


def test_fetch_icio_rejects_a_download_that_is_not_an_icio_csv(web, tmp_path):
    root, base = web
    (root / "2021.csv").write_text("<html><body>please log in</body></html>")
    target = tmp_path / "downloads"
    cfg = RunConfig(year=2021, icio_dir=target, icio_url_template=base + "/{year}.csv")
    with pytest.raises(ValueError, match="did not return an ICIO CSV"):
        fetch_icio(2021, cfg)
    assert list(target.iterdir()) == []


def test_fetch_icio_http_error_leaves_nothing_behind(web, tmp_path):
    _, base = web
    target = tmp_path / "downloads"
    cfg = RunConfig(year=2022, icio_dir=target, icio_url_template=base + "/missing_{year}.csv")
    with pytest.raises(OSError):
        fetch_icio(2022, cfg)
    assert list(target.iterdir()) == []


def test_fetch_icio_only_http_urls(tmp_path):
    cfg = RunConfig(year=2022, icio_dir=tmp_path / "d", icio_url_template=TINY.as_uri())
    with pytest.raises(ValueError, match="http"):
        fetch_icio(2022, cfg)


# --------------------------------------------------------------------------------------
# cache
# --------------------------------------------------------------------------------------


def test_cache_location_rules(tmp_path, monkeypatch):
    monkeypatch.delenv("VCMAP_CACHE", raising=False)
    plain = RunConfig(year=2022)
    assert cache_dir_for(plain) == Path.home() / ".cache" / "vcmap"
    monkeypatch.setenv("VCMAP_CACHE", str(tmp_path / "env"))
    assert cache_dir_for(plain) == tmp_path / "env"
    assert cache_path(2019, plain) == tmp_path / "env" / "icio_2019.npz"
    explicit = RunConfig(year=2022, cache_dir=tmp_path / "explicit")
    assert cache_dir_for(explicit) == tmp_path / "explicit"


def test_cache_round_trip(cfg, tmp_path, monkeypatch):
    first = load_icio(2022, cfg)
    npz = tmp_path / "cache" / "icio_2022.npz"
    assert npz.is_file()
    expected = read_icio(TINY, 2022)
    assert first.labels == expected.labels
    np.testing.assert_array_equal(first.Z, expected.Z)

    def boom(*args, **kwargs):
        raise AssertionError("the CSV was parsed again although the cache is valid")

    monkeypatch.setattr(icio, "read_icio", boom)
    second = load_icio(2022, cfg)
    assert second.year == 2022
    assert second.labels == expected.labels
    assert second.areas == expected.areas and second.sectors == expected.sectors
    assert second.Z.dtype == np.float64 and second.x.dtype == np.float64
    np.testing.assert_array_equal(second.Z, expected.Z)
    np.testing.assert_array_equal(second.x, expected.x)
    assert [p.name for p in npz.parent.iterdir()] == ["icio_2022.npz"]  # no temp files left


def test_cache_works_without_the_csv(cfg, data_dir):
    load_icio(2022, cfg)
    (data_dir / "2022.csv").unlink()
    table = load_icio(2022, cfg)
    assert table.labels == LABELS
    # and with no folder configured at all
    only_cache = RunConfig(year=2022, cache_dir=cfg.cache_dir)
    assert load_icio(2022, only_cache).labels == LABELS


def test_cache_for_another_year_is_not_used(cfg, data_dir):
    load_icio(2022, cfg)
    shutil.copy(cfg.cache_dir / "icio_2022.npz", cfg.cache_dir / "icio_2021.npz")
    with pytest.raises(FileNotFoundError, match="2021"):
        load_icio(2021, cfg)
    # with a 2021 CSV present the table is read from it and the cache is rewritten for 2021
    shutil.copy(TINY, data_dir / "2021.csv")
    assert load_icio(2021, cfg).year == 2021
    with np.load(cfg.cache_dir / "icio_2021.npz") as npz:
        assert int(npz["year"]) == 2021


def test_cache_is_rebuilt_when_the_csv_changes(cfg, data_dir):
    load_icio(2022, cfg)
    csv_path = data_dir / "2022.csv"
    lines = csv_path.read_text().splitlines()
    cells = lines[1].split(",")
    cells[2] = "17"  # AAA_A01 -> AAA_C20 flow, was 2 (a longer file, so the size differs)
    lines[1] = ",".join(cells)
    csv_path.write_text("\n".join(lines) + "\n")
    assert load_icio(2022, cfg).Z[0, 1] == 17.0
    assert load_icio(2022, cfg).Z[0, 1] == 17.0  # and the rewritten cache is valid again


def test_damaged_cache_is_rebuilt(cfg):
    load_icio(2022, cfg)
    (cfg.cache_dir / "icio_2022.npz").write_bytes(b"this is not an npz file")
    table = load_icio(2022, cfg)
    assert table.labels == LABELS
    with np.load(cfg.cache_dir / "icio_2022.npz") as npz:
        assert npz["Z"].shape == (12, 12)


def test_unwritable_cache_does_not_stop_the_run(data_dir, tmp_path):
    blocker = tmp_path / "not_a_folder"
    blocker.write_text("a file where the cache folder should be")
    cfg = RunConfig(year=2022, icio_dir=data_dir, cache_dir=blocker / "cache")
    assert load_icio(2022, cfg).labels == LABELS


def test_load_icio_uses_vcmap_cache_env(data_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("VCMAP_CACHE", str(tmp_path / "from_env"))
    load_icio(2022, RunConfig(year=2022, icio_dir=data_dir))
    assert (tmp_path / "from_env" / "icio_2022.npz").is_file()
