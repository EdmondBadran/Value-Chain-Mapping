import pytest

from vcmap.reference import DEPENDENCIES, DIMENSIONS, PRESSURES, SECTORS, SHORT_NAMES, sector_of, sectors_of


def test_the_lists_are_complete():
    assert len(SECTORS) == 50 == len(set(SHORT_NAMES.values()))
    assert (len(PRESSURES), len(DEPENDENCIES), len(DIMENSIONS)) == (13, 25, 38)


@pytest.mark.parametrize(
    ("code", "sector"),
    [
        ("1050", "C10T12"),
        ("10", "C10T12"),
        ("1", "A01"),
        ("0111", "A01"),
        ("C_10_105", "C10T12"),
        ("G_46", "G"),
        ("A_1_011_0111", "A01"),
        ("A_1_11_111", "A01"),
        ("2410", "C24A"),
        ("242", "C24B"),
        ("2432", "C24B"),
        ("3011", "C301"),
        ("303", "C302T309"),
        ("c17_18", "C17_18"),
        ("L", "L"),
    ],
)
def test_activity_codes(code, sector):
    assert sector_of(code) == sector


@pytest.mark.parametrize("code", ["", "food", "99", "00", "10500", "C_10_205", "305", "10.5"])
def test_unusable_codes_are_refused(code):
    with pytest.raises(ValueError):
        sector_of(code)


@pytest.mark.parametrize("code", ["111", "141", "620"])
def test_codes_that_may_have_lost_a_zero_are_refused(code):
    with pytest.raises(ValueError, match=f"0{code}"):
        sector_of(code)
    assert sector_of("0" + code) in ("A01", "B06")


def test_codes_that_cover_two_sectors_ask_for_more_detail():
    assert sectors_of("243") == ("C24A", "C24B")
    with pytest.raises(ValueError, match="C24A and C24B"):
        sector_of("24")


def test_every_isic_division_with_a_sector_is_mapped():
    unmapped = [d for d in range(1, 99) if not _known(f"{d:02d}")]
    # ISIC Rev. 4 has no divisions with these numbers
    assert unmapped == [4, 34, 40, 44, 48, 54, 57, 67, 76, 83, 89]


def _known(code: str) -> bool:
    try:
        return bool(sectors_of(code))
    except ValueError:
        return False
