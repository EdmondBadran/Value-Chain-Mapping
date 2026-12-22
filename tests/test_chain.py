import numpy as np
import pytest

from vcmap.chain import Tracer
from vcmap.reference import SECTORS
from vcmap.table import make_table


def test_first_tier_by_hand(tracer):
    tier = tracer.trace("AAA", "C20").tiers[0]
    by_sector = {s: v for s, v in zip(tracer.table.sectors, tier.by_sector, strict=True) if v}
    assert by_sector == {"A01": 2 / 16, "C20": 6 / 16, "K": 1 / 16}
    assert tier.by_economy.tolist() == [3 / 16, 4 / 16, 2 / 16]
    assert tier.total == 9 / 16
    assert tier.foreign_share == pytest.approx(6 / 9)


def test_tiers_are_powers_of_the_recipe_matrix(tracer):
    a = tracer.table.recipe
    column = tracer.table.labels.index("BBB_C20")
    for tier in tracer.trace("BBB", "C20", tiers=5).tiers:
        assert tier.total == pytest.approx(np.linalg.matrix_power(a, tier.number)[:, column].sum(), abs=1e-14)


@pytest.mark.parametrize("industry", [("AAA", "C20"), ("BBB", "G"), ("CHN", "G")])
def test_every_view_of_a_tier_adds_up_to_the_same_total(tracer, industry):
    chain = tracer.trace(*industry)
    for tier in chain.tiers:
        np.testing.assert_allclose(tier.sector_links.sum(axis=1), tier.by_sector, atol=1e-14)
        np.testing.assert_allclose(tier.economy_links.sum(axis=1), tier.by_economy, atol=1e-14)
        home = chain.economies.index(chain.economy)
        assert tier.by_economy[home] == pytest.approx(tier.home_by_sector.sum())
        assert tier.by_economy.sum() == pytest.approx(tier.total)
    for below, tier in zip(chain.tiers, chain.tiers[1:], strict=False):
        # nobody buys from tier t unless they sell in tier t-1
        assert (tier.sector_links.sum(axis=0)[below.by_sector == 0] == 0).all()


def test_split_economy_is_the_output_weighted_mix_of_its_halves():
    labels = ["CN1_A01", "CN2_A01", "AAA_A01"]
    flows = np.array([[1.0, 0, 0], [0, 2, 0], [3, 2, 0]])
    tracer = Tracer(make_table(labels, flows, np.array([10.0, 5, 1]), 2022))
    whole = tracer.trace("CHN", "A01").tiers[0]
    assert whole.total == pytest.approx((1 + 3 + 2 + 2) / 15)
    assert whole.foreign_share == pytest.approx(5 / 8)
    # one half can still be asked for on its own, and the other half counts as home
    assert tracer.trace("CN1", "A01").tiers[0].total == pytest.approx(0.4)


def test_kept_sectors_are_the_largest(tracer):
    chain = tracer.trace("AAA", "C20")
    codes = [chain.sectors[i] for i in chain.kept(chain.tiers[0], top=2)]
    assert codes == ["C20", "A01"]
    assert [chain.sectors[i] for i in chain.kept(chain.tiers[0], cover=0.66)] == ["C20"]
    assert len(chain.kept(chain.tiers[0], cover=1.0)) == 3


def test_problems_are_named(tracer):
    with pytest.raises(ValueError, match="'XXX' is not in the 2022 table"):
        tracer.trace("XXX", "G")
    with pytest.raises(ValueError, match="no output"):
        tracer.trace("CHN", "K")
    assert "T" in SECTORS and list(tracer.trace_many([("CHN", "K")])) == [None]
