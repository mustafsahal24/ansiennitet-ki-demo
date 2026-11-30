import pytest

from mal_treffsikkerhet import er_riktig


@pytest.mark.parametrize(
    "navn, verdi, fasit",
    [
        ("startdato", "01.08.2016", "2016-08-01"),
        ("stillingsprosent", "100", 100),
        ("stillingsprosent", "60 %", 60),
        ("stillingsprosent", "37,5", 37.5),
        ("navn", "KARI NORDMANN", "Kari Nordmann"),
        ("arbeidsgiver", "Lia AS", "Nærbutikken Lia AS"),
        ("arbeidsgiver", "NÆRBUTIKKEN LIA AS, Lillestrøm", "Nærbutikken Lia AS"),
    ],
)
def test_lik_fasit(navn, verdi, fasit):
    assert er_riktig(navn, verdi, fasit)


@pytest.mark.parametrize(
    "navn, verdi, fasit",
    [
        ("startdato", "08.01.2016", "2016-08-01"),
        ("startdato", "1. mars 2013", "2013-03-01"),
        ("stillingsprosent", "50", 100),
        ("navn", "Kari", "Kari Nordmann"),
        ("arbeidsgiver", "Solstua barnehage", "Furuly sykehjem"),
    ],
)
def test_ulik_fasit(navn, verdi, fasit):
    assert not er_riktig(navn, verdi, fasit)
