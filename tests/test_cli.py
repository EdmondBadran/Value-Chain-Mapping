"""Command line: flag parsing, exit codes, output files."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest

from conftest import FIXTURES, make_scores_df, make_tiers_df
from test_report_excel import make_tiny_result
from vcmap import cli, encore, pipeline
from vcmap.schemas import DIMENSIONS, ICIO_SECTORS, RunConfig

ASSETS_CSV = (
    "asset_id,asset_name,isic_code,country,weight\n"
    "EX01,Example Dairy Co,1050,DNK,0.5\n"
    "EX02,Example Chemicals,2011,CHN,0.25\n"
)


@pytest.fixture
def files(tmp_path: Path) -> dict[str, Path]:
    paths = {
        "assets": tmp_path / "assets.csv",
        "tiers": tmp_path / "tiers.csv",
        "scores": tmp_path / "scores.csv",
        "encore": tmp_path / "encore.csv",
        "icio": tmp_path / "icio",
        "out": tmp_path / "out",
    }
    paths["assets"].write_text(ASSETS_CSV, encoding="utf-8")
    paths["tiers"].write_text("focal\n", encoding="utf-8")
    paths["scores"].write_text("sector\n", encoding="utf-8")
    paths["encore"].write_text("isic_code\n", encoding="utf-8")
    paths["icio"].mkdir()
    return paths


@pytest.fixture
def fake_run(monkeypatch) -> list[tuple[RunConfig, Path, Path | None]]:
    """Replace pipeline.run with a recorder that returns a small hand-built result."""
    seen: list[tuple[RunConfig, Path, Path | None]] = []

    def run(cfg, assets_path, *, tiers_from=None):
        seen.append((cfg, assets_path, tiers_from))
        return make_tiny_result(["a warning from the run"])

    monkeypatch.setattr(pipeline, "run", run)
    return seen


# --------------------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------------------


def test_parser_reads_every_flag():
    args = cli.build_parser().parse_args(
        [
            "run",
            "--focals", "a.csv",
            "--year", "2019",
            "--tiers", "4",
            "--cum-threshold", "0.8",
            "--scope", "domestic",
            "--icio-dir", "icio",
            "--cache-dir", "cache",
            "--encore", "kb.xlsx",
            "--tiers-from", "t.csv",
            "--out", "results",
            "--format", "html",
        ]
    )  # fmt: skip
    assert args.command == "run"
    assert args.focals == Path("a.csv")
    assert args.year == 2019
    assert args.tiers == 4
    assert args.cum_threshold == 0.8 and args.top_n is None
    assert args.scope == "domestic"
    assert args.icio_dir == Path("icio") and args.cache_dir == Path("cache")
    assert args.encore == Path("kb.xlsx") and args.sector_scores is None
    assert args.tiers_from == Path("t.csv")
    assert args.out == Path("results")
    assert args.formats == ("html",)


def test_parser_defaults():
    args = cli.build_parser().parse_args(["run", "--focals", "a.csv", "--year", "2022"])
    assert (args.tiers, args.scope, args.out) == (3, "all", Path("out"))
    assert args.top_n is None and args.cum_threshold is None
    assert args.formats == ("xlsx", "html")
    assert args.sector_scores is None and args.encore is None and args.tiers_from is None


def test_config_for_every_flag(files, fake_run, capsys):
    code = cli.main(
        [
            "run",
            "--focals", str(files["assets"]),
            "--year", "2019",
            "--tiers", "2",
            "--top-n", "6",
            "--scope", "domestic",
            "--icio-dir", str(files["icio"]),
            "--cache-dir", str(files["out"] / "cache"),
            "--sector-scores", str(files["scores"]),
            "--out", str(files["out"]),
            "--format", "html",
        ]
    )  # fmt: skip
    assert code == 0
    ((cfg, assets_path, tiers_from),) = fake_run
    assert cfg == RunConfig(
        year=2019,
        tiers=2,
        selection="top_n",
        top_n=6,
        scope="domestic",
        icio_dir=files["icio"],
        cache_dir=files["out"] / "cache",
        sector_scores_path=files["scores"],
        out_dir=files["out"],
        formats=("html",),
    )
    assert assets_path == files["assets"]
    assert tiers_from is None


def test_default_selection_is_top_four(files, fake_run):
    cli.main(["run", "--focals", str(files["assets"]), "--year", "2022", "--out", str(files["out"])])
    cfg = fake_run[0][0]
    assert (cfg.selection, cfg.top_n, cfg.cum_threshold) == ("top_n", 4, 0.8)
    assert cfg.formats == ("xlsx", "html")


def test_cum_threshold_sets_the_selection_mode(files, fake_run):
    cli.main(
        [
            "run",
            "--focals",
            str(files["assets"]),
            "--year",
            "2022",
            "--cum-threshold",
            "0.6",
            "--out",
            str(files["out"]),
        ]
    )
    cfg = fake_run[0][0]
    assert (cfg.selection, cfg.cum_threshold, cfg.top_n) == ("cum_threshold", 0.6, 4)


def test_encore_and_tiers_from_reach_the_pipeline(files, fake_run):
    cli.main(
        [
            "run", "--focals", str(files["assets"]), "--year", "2022", "--encore", str(files["encore"]),
            "--tiers-from", str(files["tiers"]), "--out", str(files["out"]),
        ]
    )  # fmt: skip
    cfg, _, tiers_from = fake_run[0]
    assert cfg.encore_path == files["encore"]
    assert cfg.sector_scores_path is None
    assert tiers_from == files["tiers"]


def test_year_defaults_to_2022_with_tiers_from(files, fake_run):
    cli.main(["run", "--focals", str(files["assets"]), "--tiers-from", str(files["tiers"]), "--out", str(files["out"])])
    assert fake_run[0][0].year == 2022
    cli.main(
        [
            "run",
            "--focals",
            str(files["assets"]),
            "--tiers-from",
            str(files["tiers"]),
            "--year",
            "2018",
            "--out",
            str(files["out"]),
        ]
    )
    assert fake_run[1][0].year == 2018


def test_year_is_required_without_tiers_from(files, fake_run, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["run", "--focals", str(files["assets"])])
    assert exc.value.code == 2
    assert "--year" in capsys.readouterr().err
    assert fake_run == []


def test_top_n_and_cum_threshold_are_exclusive(files, fake_run, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["run", "--focals", str(files["assets"]), "--year", "2022", "--top-n", "3", "--cum-threshold", "0.8"])
    assert exc.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err
    assert fake_run == []


def test_sector_scores_and_encore_are_exclusive(files, fake_run, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(
            [
                "run", "--focals", str(files["assets"]), "--year", "2022",
                "--sector-scores", str(files["scores"]), "--encore", str(files["encore"]),
            ]
        )  # fmt: skip
    assert exc.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err


@pytest.mark.parametrize(
    "bad",
    [
        ["--tiers", "0"],
        ["--tiers", "7"],
        ["--tiers", "two"],
        ["--top-n", "0"],
        ["--cum-threshold", "0"],
        ["--cum-threshold", "1.5"],
        ["--scope", "regional"],
        ["--format", "pdf"],
        ["--format", ""],
    ],
)
def test_bad_values_are_rejected(files, fake_run, bad):
    with pytest.raises(SystemExit) as exc:
        cli.main(["run", "--focals", str(files["assets"]), "--year", "2022", *bad])
    assert exc.value.code == 2
    assert fake_run == []


def test_format_list_is_split_and_deduplicated():
    args = cli.build_parser().parse_args(["run", "--focals", "a.csv", "--year", "2022", "--format", "html, xlsx,html"])
    assert args.formats == ("html", "xlsx")


@pytest.mark.parametrize("argv", [["--help"], ["run", "--help"], ["build-scores", "--help"]])
def test_help_exits_zero(argv, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(argv)
    assert exc.value.code == 0
    assert "usage: vcmap" in capsys.readouterr().out


def test_run_help_lists_the_flags(capsys):
    with pytest.raises(SystemExit):
        cli.main(["run", "--help"])
    out = capsys.readouterr().out
    for flag in (
        "--focals", "--year", "--tiers", "--top-n", "--cum-threshold", "--scope", "--icio-dir",
        "--cache-dir", "--sector-scores", "--encore", "--tiers-from", "--out", "--format",
    ):  # fmt: skip
        assert flag in out


def test_no_command_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 2


def test_module_entry_point_help():
    done = subprocess.run([sys.executable, "-m", "vcmap", "run", "--help"], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert "--focals" in done.stdout


# --------------------------------------------------------------------------------------
# User errors -> exit 2
# --------------------------------------------------------------------------------------


def test_missing_assets_file_exits_2(files, fake_run, capsys):
    code = cli.main(["run", "--focals", str(files["assets"].with_name("nope.csv")), "--year", "2022"])
    err = capsys.readouterr().err
    assert code == 2
    assert err.startswith("vcmap: error: assets file not found")
    assert len(err.strip().splitlines()) == 1
    assert fake_run == []


@pytest.mark.parametrize(
    ("extra", "text"),
    [
        (["--tiers-from", "missing_tiers.csv"], "tiers file not found"),
        (["--sector-scores", "missing_scores.csv"], "sector score file not found"),
        (["--encore", "missing_kb.xlsx"], "ENCORE file not found"),
        (["--icio-dir", "missing_dir"], "ICIO folder not found"),
    ],
)
def test_missing_inputs_exit_2(files, fake_run, capsys, tmp_path, extra, text):
    extra = [str(tmp_path / e) if e.startswith("missing") else e for e in extra]
    code = cli.main(["run", "--focals", str(files["assets"]), "--year", "2022", *extra])
    assert code == 2
    assert text in capsys.readouterr().err
    assert fake_run == []


def test_value_error_from_the_pipeline_is_one_line(files, monkeypatch, capsys):
    def boom(cfg, assets_path, *, tiers_from=None):
        raise ValueError("asset EX02: division 24 needs a group\nuse a four-digit code")

    monkeypatch.setattr(pipeline, "run", boom)
    code = cli.main(["run", "--focals", str(files["assets"]), "--year", "2022", "--out", str(files["out"])])
    err = capsys.readouterr().err
    assert code == 2
    assert err.strip() == "vcmap: error: asset EX02: division 24 needs a group use a four-digit code"
    assert not files["out"].exists()


def test_file_not_found_from_the_pipeline_exits_2(files, monkeypatch, capsys):
    def boom(cfg, assets_path, *, tiers_from=None):
        raise FileNotFoundError("No ICIO table for 2022 found in icio")

    monkeypatch.setattr(pipeline, "run", boom)
    assert cli.main(["run", "--focals", str(files["assets"]), "--year", "2022"]) == 2
    assert "No ICIO table for 2022" in capsys.readouterr().err


# --------------------------------------------------------------------------------------
# Outputs
# --------------------------------------------------------------------------------------


def test_run_writes_both_files_and_reports_to_stderr(files, fake_run, capsys):
    code = cli.main(["run", "--focals", str(files["assets"]), "--year", "2022", "--out", str(files["out"])])
    captured = capsys.readouterr()
    assert code == 0
    xlsx, html = files["out"] / "value_chain.xlsx", files["out"] / "dashboard.html"
    assert xlsx.is_file() and html.is_file()
    assert openpyxl.load_workbook(xlsx).sheetnames[0] == "Introduction"
    assert "vcmap-data" in html.read_text(encoding="utf-8")
    assert "1 asset(s)" in captured.err
    assert "value_chain.xlsx" in captured.err and "dashboard.html" in captured.err
    assert "warning: a warning from the run" in captured.err


@pytest.mark.parametrize(
    ("fmt", "present", "absent"),
    [("xlsx", "value_chain.xlsx", "dashboard.html"), ("html", "dashboard.html", "value_chain.xlsx")],
)
def test_format_selects_the_files(files, fake_run, fmt, present, absent):
    cli.main(["run", "--focals", str(files["assets"]), "--year", "2022", "--format", fmt, "--out", str(files["out"])])
    assert (files["out"] / present).is_file()
    assert not (files["out"] / absent).exists()


def test_end_to_end_with_a_tiers_file(files, capsys):
    rows = []
    for focal in ("DNK_C10T12", "CN1_C20"):
        rows += [(focal, 1, 1, "G", 0.5), (focal, 1, 2, "K", 0.25), (focal, 2, 1, "G", 0.4), (focal, 2, 2, "A01", 0.1)]
    make_tiers_df(rows).to_csv(files["tiers"], index=False)
    make_scores_df({"G": {"emissions_ghg": 3}, "K": {"emissions_ghg": 5}, "A01": {"pollination": 4}}).to_csv(
        files["scores"]
    )
    code = cli.main(
        [
            "run", "--focals", str(files["assets"]), "--tiers-from", str(files["tiers"]),
            "--sector-scores", str(files["scores"]), "--tiers", "2", "--out", str(files["out"]),
        ]
    )  # fmt: skip
    err = capsys.readouterr().err
    assert code == 0, err
    assert "2 asset(s), 2 focal column(s), year 2022, 2 tier(s)" in err
    assert "CN1" in err  # the CHN remap warning is printed
    wb = openpyxl.load_workbook(files["out"] / "value_chain.xlsx")
    skeleton = wb["Value Chain Skeleton"]
    header = [c.value for c in skeleton[1]]
    assert "coverage_tier2" in header and "coverage_tier3" not in header
    assert skeleton.cell(row=3, column=5).value == "CN1_C20"
    assert skeleton.cell(row=2, column=6).value == pytest.approx(1.25)


# --------------------------------------------------------------------------------------
# build-scores
# --------------------------------------------------------------------------------------


def test_build_scores_writes_a_commented_csv_that_loads_back(tmp_path: Path, capsys):
    out = tmp_path / "nested" / "sector_scores.csv"
    code = cli.main(["build-scores", "--encore", str(FIXTURES / "encore_subset.csv"), "--out", str(out)])
    assert code == 0, capsys.readouterr().err
    lines = out.read_text(encoding="utf-8").splitlines()
    header = [ln for ln in lines if ln.startswith("#")]
    assert header and "CC BY-SA 4.0" in "\n".join(header)
    assert "ENCORE Partners (Global Canopy, UNEP FI and UNEP-WCMC)" in "\n".join(header)
    assert "encore_subset.csv" not in "\n".join(header)  # the input file name is not written
    assert lines[len(header)].startswith("sector,")
    table = encore.load_sector_scores(out)
    assert list(table.index) == list(ICIO_SECTORS)
    assert list(table.columns[:38]) == list(DIMENSIONS)


def test_build_scores_missing_file_exits_2(tmp_path: Path, capsys):
    code = cli.main(["build-scores", "--encore", str(tmp_path / "nope.xlsx"), "--out", str(tmp_path / "s.csv")])
    assert code == 2
    assert "ENCORE file not found" in capsys.readouterr().err
    assert not (tmp_path / "s.csv").exists()


def test_build_scores_requires_both_flags(tmp_path: Path):
    with pytest.raises(SystemExit) as exc:
        cli.main(["build-scores", "--encore", str(tmp_path / "x.csv")])
    assert exc.value.code == 2


# --------------------------------------------------------------------------------------
# ENCORE workbook with more than one sheet
# --------------------------------------------------------------------------------------


def write_two_sheet_encore(path: Path) -> Path:
    """Two sheets that both carry ENCORE headers; they rate the activity under sector G 4 and 1."""
    wb = openpyxl.Workbook()
    for i, (name, rating) in enumerate((("Knowledge base", 4), ("Draft", 1))):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = name
        ws.append(["isic_code", *DIMENSIONS])
        ws.append(["G_46_461", *([rating] * len(DIMENSIONS))])
    wb.save(path)
    return path


def test_parser_reads_the_sheet_flags():
    run = cli.build_parser().parse_args(["run", "--focals", "a.csv", "--year", "2022"])
    assert run.encore_sheet is None
    run = cli.build_parser().parse_args(
        ["run", "--focals", "a.csv", "--year", "2022", "--encore", "kb.xlsx", "--encore-sheet", "Draft"]
    )
    assert run.encore_sheet == "Draft"
    build = cli.build_parser().parse_args(["build-scores", "--encore", "kb.xlsx", "--out", "s.csv", "--sheet", "Draft"])
    assert build.sheet == "Draft"


def test_encore_sheet_reaches_the_config(files, fake_run):
    code = cli.main(
        [
            "run", "--focals", str(files["assets"]), "--year", "2022", "--encore", str(files["encore"]),
            "--encore-sheet", "Knowledge base", "--out", str(files["out"]),
        ]
    )  # fmt: skip
    assert code == 0
    cfg = fake_run[0][0]
    assert (cfg.encore_path, cfg.encore_sheet) == (files["encore"], "Knowledge base")


def test_encore_sheet_without_encore_is_a_usage_error(files, fake_run, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["run", "--focals", str(files["assets"]), "--year", "2022", "--encore-sheet", "Draft"])
    assert exc.value.code == 2
    assert "--encore-sheet only applies together with --encore" in capsys.readouterr().err
    assert fake_run == []


def test_run_with_a_multi_sheet_workbook(files, tmp_path: Path, capsys):
    files["assets"].write_text(
        "asset_id,asset_name,isic_code,country\nEX01,Example Trader,4610,DNK\n", encoding="utf-8"
    )
    make_tiers_df([("DNK_G", 1, 1, "G", 0.5)]).to_csv(files["tiers"], index=False)
    workbook = write_two_sheet_encore(tmp_path / "kb.xlsx")
    base = [
        "run", "--focals", str(files["assets"]), "--tiers-from", str(files["tiers"]), "--tiers", "1",
        "--encore", str(workbook), "--out", str(files["out"]),
    ]  # fmt: skip

    assert cli.main(base) == 2
    err = capsys.readouterr().err
    assert "several sheets" in err and len(err.strip().splitlines()) == 1
    assert not files["out"].exists()

    assert cli.main([*base, "--encore-sheet", "Knowledge base"]) == 0
    capsys.readouterr()
    wb = openpyxl.load_workbook(files["out"] / "value_chain.xlsx")
    sheet = wb["Sector Scores"]
    header = [c.value for c in sheet[1]]
    row_g = next(r for r in sheet.iter_rows(min_row=2) if r[0].value == "G")
    assert row_g[header.index("Emissions of GHG")].value == 4


def test_build_scores_with_a_multi_sheet_workbook(tmp_path: Path, capsys):
    workbook = write_two_sheet_encore(tmp_path / "kb.xlsx")
    out = tmp_path / "scores.csv"
    assert cli.main(["build-scores", "--encore", str(workbook), "--out", str(out)]) == 2
    assert "several sheets" in capsys.readouterr().err
    assert not out.exists()

    assert cli.main(["build-scores", "--encore", str(workbook), "--sheet", "Draft", "--out", str(out)]) == 0
    assert encore.load_sector_scores(out).at["G", "emissions_ghg"] == 1
    assert cli.main(["build-scores", "--encore", str(workbook), "--sheet", "Knowledge base", "--out", str(out)]) == 0
    assert encore.load_sector_scores(out).at["G", "emissions_ghg"] == 4
