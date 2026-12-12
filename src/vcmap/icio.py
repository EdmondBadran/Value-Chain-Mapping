"""Read, locate and cache OECD ICIO tables.

File layout (one CSV per year, header row, first column `V1` holds the row labels):

* rows: the industries as `AREA_SECTOR` (4250 of them in the 2025 edition), then `TLS`, `VA`, `OUT`;
* columns: `V1`, the same industries in the same order, then final-demand columns, then `OUT`.

Nothing here hard-codes 4250: the industry count is whatever precedes the first `TLS`/`VA`/`OUT` row.
"""

from __future__ import annotations

import csv
import logging
import os
import re
import shutil
import tempfile
import urllib.request
import zipfile
from itertools import zip_longest
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
import pandas as pd

from vcmap.schemas import IcioTable, RunConfig

log = logging.getLogger(__name__)

ICIO_PAGE = "http://oe.cd/icio"
SUMMARY_ROWS = ("TLS", "VA", "OUT")
CACHE_VERSION = 1
_NO_STAMP = (-1, -1)


# --------------------------------------------------------------------------------------
# Locating and fetching the CSV
# --------------------------------------------------------------------------------------


def _not_found_message(year: int, where: str) -> str:
    return (
        f"No ICIO table for {year} found {where}. Expected '{year}.csv', or a .csv file whose name contains "
        f"'{year}'. Download the OECD Inter-Country Input-Output tables (CSV, one file per year) from "
        f"{ICIO_PAGE} and pass the folder that holds them with --icio-dir <folder>."
    )


def icio_path(year: int, icio_dir: Path) -> Path:
    """Locate the table for `year` in `icio_dir`.

    Accepts `{year}.csv`, or any other .csv file in the folder whose name ends in the year as its
    last four-digit number (`ICIO2025_2022.csv` is the 2022 table of the 2025 edition, not a 2025
    table). `{year}.csv` wins if it exists. Raises FileNotFoundError when nothing matches
    and ValueError when several differently named files match.
    """
    icio_dir = Path(icio_dir)
    if not icio_dir.is_dir():
        raise FileNotFoundError(_not_found_message(year, f"because the folder {icio_dir} does not exist"))
    exact = icio_dir / f"{year}.csv"
    if exact.is_file():
        return exact
    year_in_name = re.compile(rf"(?<!\d){year}(?!\d)(?!.*(?<!\d)\d{{4}}(?!\d))")
    matches = sorted(
        p for p in icio_dir.iterdir() if p.is_file() and p.suffix.lower() == ".csv" and year_in_name.search(p.stem)
    )
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        names = ", ".join(p.name for p in matches)
        raise ValueError(
            f"More than one ICIO file for {year} in {icio_dir} ({names}). Keep one, or name it {year}.csv."
        )
    raise FileNotFoundError(_not_found_message(year, f"in {icio_dir}"))


def cache_dir_for(cfg: RunConfig) -> Path:
    """cfg.cache_dir, else the VCMAP_CACHE environment variable, else ~/.cache/vcmap."""
    if cfg.cache_dir is not None:
        return Path(cfg.cache_dir)
    env = os.environ.get("VCMAP_CACHE")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "vcmap"


def cache_path(year: int, cfg: RunConfig) -> Path:
    return cache_dir_for(cfg) / f"icio_{year}.npz"


def _data_dir(cfg: RunConfig) -> Path | None:
    """Folder that holds (or receives) the CSV files."""
    if cfg.icio_dir is not None:
        return Path(cfg.icio_dir)
    if cfg.icio_url_template:
        return cache_dir_for(cfg)
    return None


def fetch_icio(year: int, cfg: RunConfig) -> Path:
    """Return a local path to the year's CSV.

    Looks in cfg.icio_dir first. The file is downloaded only when it is missing and
    cfg.icio_url_template is set (the template contains `{year}` and must point at the CSV itself).
    The download goes to cfg.icio_dir, or to the cache folder when icio_dir is not set.
    """
    folder = _data_dir(cfg)
    if folder is None:
        raise FileNotFoundError(
            f"No ICIO folder was given for {year}. Pass --icio-dir <folder> holding {year}.csv "
            f"(download the tables from {ICIO_PAGE}), or use --tiers-from to skip the ICIO table."
        )
    try:
        return icio_path(year, folder)
    except FileNotFoundError:
        if not cfg.icio_url_template:
            raise
    url = cfg.icio_url_template.replace("{year}", str(year))
    return _download(url, folder / f"{year}.csv")


def _download(url: str, dest: Path) -> Path:
    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError(f"icio_url_template must give an http or https URL, got {url!r}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=f"{dest.name}.", suffix=".part")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(url, timeout=60) as resp:
            shutil.copyfileobj(resp, out, 1 << 20)
        with open(tmp, "rb") as fh:
            first_line = fh.read(4096).split(b"\n", 1)[0].decode("utf-8", errors="replace")
        fields = first_line.strip().split(",")
        if len(fields) < 3 or "_" not in fields[1]:
            raise ValueError(f"{url} did not return an ICIO CSV (first line starts {first_line[:60]!r})")
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return dest


# --------------------------------------------------------------------------------------
# Parsing the CSV
# --------------------------------------------------------------------------------------


def _split_labels(labels: list[str]) -> tuple[list[str], list[str]]:
    """Split `AREA_SECTOR` labels at the first underscore (sector codes such as C17_18 contain one)."""
    areas: list[str] = []
    sectors: list[str] = []
    for lab in labels:
        area, sep, sector = lab.partition("_")
        if not sep or not area or not sector:
            raise ValueError(f"Industry label {lab!r} is not of the form AREA_SECTOR")
        areas.append(area)
        sectors.append(sector)
    return areas, sectors


def _scan_labels(path: Path) -> tuple[list[str], list[str]]:
    """Header fields and the first field of every data row, without parsing the numbers."""
    row_labels: list[str] = []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        header = next(csv.reader([fh.readline()]), [])
        for line in fh:
            if line.strip():
                row_labels.append(line.split(",", 1)[0].strip().strip('"'))
    return header, row_labels


def read_icio(path: Path, year: int) -> IcioTable:
    """Parse an ICIO CSV into an IcioTable.

    Only the industry columns are parsed (as float64); the final-demand columns are skipped.
    Blank or NA cells count as 0. Raises ValueError when the TLS/VA/OUT rows are missing or the
    column order differs from the row order.
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"ICIO file not found: {path}")
    header, row_labels = _scan_labels(path)

    n = next((i for i, lab in enumerate(row_labels) if lab in SUMMARY_ROWS), None)
    if n is None:
        raise ValueError(f"{path.name}: no TLS, VA or OUT row found, so the industry rows cannot be told apart")
    tail = row_labels[n:]
    missing = [r for r in SUMMARY_ROWS if r not in tail]
    if missing:
        raise ValueError(f"{path.name}: missing row(s) {missing}; expected TLS, VA and OUT after the industry rows")
    repeated = [r for r in SUMMARY_ROWS if tail.count(r) > 1]
    if repeated:
        raise ValueError(f"{path.name}: row(s) {repeated} appear more than once")
    labels = row_labels[:n]
    if n == 0:
        raise ValueError(f"{path.name}: no industry rows before TLS/VA/OUT")
    if len(set(labels)) != n:
        dup = next(lab for lab in labels if labels.count(lab) > 1)
        raise ValueError(f"{path.name}: duplicate industry label {dup!r}")
    areas, sectors = _split_labels(labels)

    for pos, (row_lab, col_lab) in enumerate(zip_longest(labels, header[1 : n + 1]), start=1):
        if row_lab != col_lab:
            raise ValueError(
                f"{path.name}: column order differs from row order at industry {pos} "
                f"(row label {row_lab!r}, column label {col_lab!r})"
            )

    df = pd.read_csv(
        path,
        usecols=list(range(n + 1)),
        index_col=0,
        dtype={c: np.float64 for c in labels},
        encoding="utf-8-sig",
    )
    index = [str(v).strip() for v in df.index]
    if index != row_labels:
        raise ValueError(f"{path.name}: row labels changed while parsing; is the file well-formed CSV?")
    values = df.to_numpy(dtype=np.float64)
    del df

    Z = np.array(values[:n], dtype=np.float64, order="C", copy=True)
    x = np.array(values[n + tail.index("OUT")], dtype=np.float64, copy=True)
    del values
    Z[np.isnan(Z)] = 0.0
    x[np.isnan(x)] = 0.0
    return IcioTable(year=year, labels=labels, areas=areas, sectors=sectors, Z=Z, x=x)


# --------------------------------------------------------------------------------------
# Cache
# --------------------------------------------------------------------------------------


def _stamp(path: Path | None) -> tuple[int, int]:
    """(size, mtime in ns) of the source CSV; used to notice that the CSV changed since the cache was written."""
    if path is None:
        return _NO_STAMP
    st = Path(path).stat()
    return (st.st_size, st.st_mtime_ns)


def _write_cache(path: Path, table: IcioTable, stamp: tuple[int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f"{path.stem}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            np.savez(
                fh,
                Z=table.Z,
                x=table.x,
                labels=np.array(table.labels, dtype=str),
                year=np.int64(table.year),
                version=np.int64(CACHE_VERSION),
                source=np.array(stamp, dtype=np.int64),
            )
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _read_cache(path: Path, year: int, stamp: tuple[int, int]) -> IcioTable | None:
    """The cached table, or None if the file is absent, damaged, for another year or older than the CSV."""
    if not path.is_file():
        return None
    try:
        with np.load(path, allow_pickle=False) as npz:
            if int(npz["version"]) != CACHE_VERSION or int(npz["year"]) != year:
                log.info("ignoring cache %s: written for another year or format", path)
                return None
            cached = (int(npz["source"][0]), int(npz["source"][1]))
            if stamp != _NO_STAMP and cached != _NO_STAMP and cached != stamp:
                log.info("ignoring cache %s: the source CSV changed", path)
                return None
            Z = npz["Z"]
            x = npz["x"]
            labels = [str(v) for v in npz["labels"]]
        n = len(labels)
        if Z.dtype != np.float64 or x.dtype != np.float64 or Z.shape != (n, n) or x.shape != (n,):
            log.info("ignoring cache %s: array shapes do not match the labels", path)
            return None
        areas, sectors = _split_labels(labels)
    except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile) as exc:
        log.info("ignoring cache %s: %s", path, exc)
        return None
    return IcioTable(year=year, labels=labels, areas=areas, sectors=sectors, Z=Z, x=x)


def load_icio(year: int, cfg: RunConfig) -> IcioTable:
    """read_icio with an .npz cache at {cache_dir}/icio_{year}.npz.

    The cache is used when it was written for `year` and, if the CSV is present, when the CSV has
    not changed since. Otherwise the CSV is read (downloaded first if cfg.icio_url_template is set
    and the file is missing) and the cache is rewritten. A cache that cannot be written is not an error.
    """
    cpath = cache_path(year, cfg)
    local: Path | None = None
    if cfg.icio_dir is not None:
        try:
            local = icio_path(year, Path(cfg.icio_dir))
        except FileNotFoundError:
            local = None
    table = _read_cache(cpath, year, _stamp(local))
    if table is not None:
        return table
    source = local if local is not None else fetch_icio(year, cfg)
    table = read_icio(source, year)
    try:
        _write_cache(cpath, table, _stamp(source))
    except OSError as exc:
        log.warning("could not write the ICIO cache %s: %s", cpath, exc)
    return table
