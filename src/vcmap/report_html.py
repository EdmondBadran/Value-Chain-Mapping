"""Self-contained HTML dashboard."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from vcmap import __version__
from vcmap.schemas import DIMENSION_LABELS, DIMENSIONS, ICIO_SECTORS, KIND, RunResult

TEMPLATE_PATH = Path(__file__).parent / "templates" / "dashboard.html"
PLACEHOLDER = "__DATA__"

_MEASURES = ("cumulative", "maximum", "weighted", "weighted_norm")
_TOTAL_KEYS = {
    "cumulative": "total_cumulative",
    "maximum": "total_maximum",
    "weighted": "total_weighted",
    "weighted_norm": "total_weighted_norm",
}


def _py(v: Any) -> Any:
    """Plain Python scalar; NaN and missing become None so the JSON stays valid."""
    if v is None:
        return None
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float) and v != v:
        return None
    return v


def _selection_text(result: RunResult) -> str:
    cfg = result.config
    if cfg.selection == "cum_threshold":
        return f"sectors up to {cfg.cum_threshold:.0%} of each tier"
    return f"top {cfg.top_n} sectors per tier"


def _scope_text(result: RunResult) -> str:
    return "domestic suppliers only" if result.config.scope == "domestic" else "suppliers in all economies"


def build_payload(result: RunResult) -> dict[str, Any]:
    """The data embedded in the page: one entry per asset plus run-level metadata."""
    cfg = result.config
    summary = {}
    for rec in result.summary.to_dict("records"):
        summary[(str(rec["asset_id"]), rec["dimension"])] = rec
    totals = {(str(rec["asset_id"]), rec["kind"]): rec for rec in result.totals.to_dict("records")}

    assets: list[dict[str, Any]] = []
    for a in result.assets.to_dict("records"):
        asset_id = str(a["asset_id"])
        scores = {m: [_py(summary.get((asset_id, d), {}).get(m, 0)) for d in DIMENSIONS] for m in _MEASURES}
        asset_totals = {}
        for kind in ("pressure", "dependency"):
            rec = totals.get((asset_id, kind), {})
            asset_totals[kind] = {m: _py(rec.get(_TOTAL_KEYS[m], 0)) for m in _MEASURES}
        any_total = totals.get((asset_id, "pressure"), totals.get((asset_id, "dependency"), {}))

        tier_rows = result.tiers[result.tiers["focal"] == a["focal"]].sort_values(["tier", "rank"], kind="stable")
        contributions = result.contributions[result.contributions["asset_id"] == asset_id]
        assets.append(
            {
                "id": asset_id,
                "name": _py(a["asset_name"]),
                "isic": _py(a["isic_code"]),
                "country": _py(a["country"]),
                "weight": _py(a.get("weight")),
                "focal": _py(a["focal"]),
                "sector": _py(a["icio_sector"]),
                "sector_name": ICIO_SECTORS.get(a["icio_sector"], a["icio_sector"]),
                "captured_share_sum": _py(any_total.get("captured_share_sum", 0.0)),
                "coverage": [_py(any_total.get(f"coverage_tier{t}", 0.0)) for t in range(1, cfg.tiers + 1)],
                "totals": asset_totals,
                "scores": scores,
                "tiers": [
                    {
                        "tier": _py(r.tier),
                        "rank": _py(r.rank),
                        "sector": _py(r.sector),
                        "name": _py(r.sector_name),
                        "share": _py(r.share),
                        "cum_share": _py(r.cum_share),
                    }
                    for r in tier_rows.itertuples(index=False)
                ],
                "contributions": [
                    {
                        "sector": _py(r.sector),
                        "name": _py(r.sector_name),
                        "share_sum": _py(r.share_sum),
                        "share_norm": _py(r.share_norm),
                    }
                    for r in contributions.itertuples(index=False)
                ],
            }
        )

    return {
        "meta": {
            "year": cfg.year,
            "tiers": cfg.tiers,
            "selection": _selection_text(result),
            "scope": _scope_text(result),
            "version": __version__,
            "n_assets": len(assets),
        },
        "dimensions": [{"key": d, "label": DIMENSION_LABELS[d], "kind": KIND[d]} for d in DIMENSIONS],
        "warnings": list(result.warnings),
        "assets": assets,
    }


def embed_json(payload: dict[str, Any]) -> str:
    """JSON that is safe inside a script element: no raw <, > or & can close the tag or open a comment."""
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def write_html(result: RunResult, path: Path) -> Path:
    """Write the dashboard as one self-contained file and return its path."""
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    if template.count(PLACEHOLDER) != 1:
        raise ValueError(f"dashboard template must contain {PLACEHOLDER} exactly once")
    html = template.replace(PLACEHOLDER, embed_json(build_payload(result)))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    return path
