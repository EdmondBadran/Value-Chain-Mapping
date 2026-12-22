"""Follow one industry's purchases upstream, tier by tier.

Tier 1 is the industry's own recipe: what it buys per unit of output. Tier 2 is what tier 1 suppliers buy
to make those inputs, and so on. With A the recipe matrix and v(1) the industry's column of A:

    v(t) = A v(t-1)              value bought in tier t, per unit of the industry's output
    L(t) = A diag(v(t-1))        who sells it to whom; rows sum to v(t)
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass

import numpy as np

from vcmap.reference import SPLIT_ECONOMIES
from vcmap.table import Table


@dataclass(frozen=True)
class Tier:
    """One step upstream. Every array is in value per unit of the industry's output."""

    number: int
    total: float
    by_sector: np.ndarray  # (sectors,)
    home_by_sector: np.ndarray  # (sectors,) the part made in the industry's own economy
    by_economy: np.ndarray  # (economies,)
    sector_links: np.ndarray  # (sectors, sectors) supplier sector -> buyer sector
    economy_links: np.ndarray  # (economies, economies) supplier economy -> buyer economy

    @property
    def foreign_share(self) -> float:
        return 1 - float(self.home_by_sector.sum()) / self.total if self.total > 0 else 0.0


@dataclass(frozen=True)
class Chain:
    year: int
    economy: str
    sector: str
    economies: list[str]
    sectors: list[str]
    tiers: list[Tier]

    def kept(self, tier: Tier, top: int = 4, cover: float | None = None) -> list[int]:
        """Positions of the main supplier sectors: the `top` largest, or as many as reach the `cover` share."""
        order = [int(i) for i in np.lexsort((self.sectors, -tier.by_sector / (tier.total or 1)))]
        order = [i for i in order if tier.by_sector[i] > 0]
        if cover is None:
            return order[:top]
        reached = np.cumsum(tier.by_sector[order]) / tier.total >= cover if order else np.array([])
        return order[: int(np.argmax(reached)) + 1] if reached.any() else order


class Tracer:
    """Traces industries of one table; the summed recipes are prepared once and shared."""

    def __init__(self, table: Table):
        self.table = table
        n = len(table.labels)
        self._to_sector = np.zeros((len(table.sectors), n))
        self._to_sector[table.sector_at, np.arange(n)] = 1
        self._to_economy = np.zeros((len(table.economies), n))
        self._to_economy[table.economy_at, np.arange(n)] = 1
        self._sector_recipe = self._to_sector @ table.recipe
        self._economy_recipe = self._to_economy @ table.recipe

    def members(self, economy: str, sector: str) -> tuple[str, np.ndarray]:
        """The industry's columns and the economy they count as home. China and Mexico have two columns each."""
        t = self.table
        home = SPLIT_ECONOMIES.get(economy, economy)
        if home not in t.economies:
            raise ValueError(f"economy {economy!r} is not in the {t.year} table; use a code such as FRA, or ROW")
        if sector not in t.sectors:
            raise ValueError(f"sector {sector!r} is not in the table")
        if economy in SPLIT_ECONOMIES:
            columns = np.array([i for i, label in enumerate(t.labels) if label == f"{economy}_{sector}"], dtype=int)
        else:
            columns = np.flatnonzero(
                (t.economy_at == t.economies.index(home)) & (t.sector_at == t.sectors.index(sector))
            )
        return home, columns

    def trace(self, economy: str, sector: str, tiers: int = 3) -> Chain:
        chain = next(self.trace_many([(economy, sector)], tiers))
        if chain is None:
            raise ValueError(f"{economy}_{sector} has no output in the {self.table.year} table, so it has no suppliers")
        return chain

    def trace_many(self, industries: Iterable[tuple[str, str]], tiers: int = 3) -> Iterator[Chain | None]:
        """One chain per industry, in order; None where the industry has no output."""
        if tiers < 1:
            raise ValueError("tiers must be at least 1")
        t = self.table
        found = [(economy, sector, *self.members(economy, sector)) for economy, sector in industries]
        # Columns of a split economy are averaged by their output, which gives the recipe of the whole.
        bought = np.zeros((len(t.labels), len(found)))
        for k, (_, _, _, columns) in enumerate(found):
            weight = t.output[columns]
            if weight.sum() > 0:
                bought[:, k] = t.recipe[:, columns] @ (weight / weight.sum())
        steps = [bought]
        for _ in range(tiers - 1):
            steps.append(t.recipe @ steps[-1])

        for k, (economy, sector, home, columns) in enumerate(found):
            if not t.output[columns].sum() > 0:
                yield None
                continue
            at_home = t.economy_at == t.economies.index(home)
            out: list[Tier] = []
            for number in range(1, tiers + 1):
                v = steps[number - 1][:, k]
                by_sector = np.bincount(t.sector_at, v, len(t.sectors))
                by_economy = np.bincount(t.economy_at, v, len(t.economies))
                if number == 1:
                    sector_links = np.zeros((len(t.sectors),) * 2)
                    sector_links[:, t.sectors.index(sector)] = by_sector
                    economy_links = np.zeros((len(t.economies),) * 2)
                    economy_links[:, t.economies.index(home)] = by_economy
                else:
                    before = steps[number - 2][:, k]
                    sector_links = (self._sector_recipe * before) @ self._to_sector.T
                    economy_links = (self._economy_recipe * before) @ self._to_economy.T
                out.append(
                    Tier(
                        number=number,
                        total=float(v.sum()),
                        by_sector=by_sector,
                        home_by_sector=np.bincount(t.sector_at, np.where(at_home, v, 0), len(t.sectors)),
                        by_economy=by_economy,
                        sector_links=sector_links,
                        economy_links=economy_links,
                    )
                )
            yield Chain(t.year, economy, sector, t.economies, t.sectors, out)
