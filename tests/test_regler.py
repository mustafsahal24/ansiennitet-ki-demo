from datetime import date

from ansiennitet.models import Egenerklaering, Felt, Periode
from ansiennitet.regler import (
    finn_mangler,
    finn_motstrid,
    finn_overlapp,
    lag_periode,
    regn_maaneder,
    samme_arbeidsgiver,
    sammenlign_egenerklaering,
    sjekk_navn,
    tolk_dato,
)

FODT = date(1990, 1, 1)


def lag(fodselsdato=FODT, **endringer):
    """Kjører lag_periode på en gyldig attest med endringene i argumentene."""
    verdier = {
        "navn": "Kari Nordmann",
        "arbeidsgiver": "Solstua barnehage",
        "startdato": "01.08.2016",
        "sluttdato": "31.07.2019",
        "stillingsprosent": "60 %",
    } | endringer
    felt = {
        navn: verdi if isinstance(verdi, Felt) else Felt(verdi, 1.0)
        for navn, verdi in verdier.items()
    }
    periode, flagg = lag_periode("a.pdf", felt, fodselsdato)
    return periode, [f.melding for f in flagg]


def periode(start, slutt, fil="a.pdf", arbeidsgiver=None):
    return Periode(fil, arbeidsgiver or fil, start, slutt, 100.0)


def test_tolk_dato_gyldig():
    assert tolk_dato("31.07.2019") == date(2019, 7, 31)


def test_tolk_dato_mangler_eller_ugyldig():
    assert tolk_dato(None) is None
    assert tolk_dato("31.02.2019") is None
    assert tolk_dato("1. mars 2013") is None


def test_gyldig_attest_gir_periode_uten_flagg():
    resultat, meldinger = lag()
    assert resultat == Periode(
        "a.pdf", "Solstua barnehage", date(2016, 8, 1), date(2019, 7, 31), 60.0
    )
    assert meldinger == []


def test_manglende_felt_flagges():
    assert lag(navn=Felt(None, 0.0))[1] == ["Navn mangler"]


def test_usikkert_felt_flagges():
    assert lag(navn=Felt("Kari", 0.5))[1] == ["Navn er usikker"]


def test_manglende_startdato_gir_ett_flagg_og_ingen_periode():
    assert lag(startdato=Felt(None, 0.0)) == (None, ["Startdato mangler"])


def test_ugyldig_startdato_gir_ingen_periode():
    assert lag(startdato="31.02.2016") == (None, ["Startdato er ugyldig"])


def test_manglende_sluttdato_gir_apen_periode():
    resultat, meldinger = lag(sluttdato=Felt(None, 0.0))
    assert resultat.slutt is None
    assert meldinger == ["Sluttdato mangler"]


def test_ugyldig_sluttdato_gir_apen_periode():
    resultat, meldinger = lag(sluttdato="31.02.2019")
    assert resultat.slutt is None
    assert meldinger == ["Sluttdato er ugyldig"]


def test_sluttdato_for_startdato():
    assert lag(sluttdato="01.01.2015") == (None, ["Sluttdato er før startdato"])


def test_startdato_etter_i_dag():
    resultat = lag(startdato="01.01.2099", sluttdato=Felt(None, 0.0))
    assert resultat == (None, ["Sluttdato mangler", "Startdato er etter dagens dato"])


def test_sluttdato_frem_i_tid_gir_apen_periode():
    resultat, meldinger = lag(sluttdato="01.01.2099")
    assert resultat.slutt is None
    assert meldinger == ["Sluttdato er frem i tid"]


def test_startdato_for_18_aar_flyttes():
    resultat, meldinger = lag(date(1998, 6, 20), startdato="01.01.2000")
    assert resultat.start == date(2016, 6, 20)
    assert meldinger == ["Startdato flyttet til 18-årsdagen 20.06.2016"]


def test_periode_for_18_aar_droppes():
    resultat = lag(date(2005, 1, 1))
    assert resultat == (None, ["Perioden er før fylte 18 år og telles ikke"])


def test_fodt_skuddaarsdagen():
    resultat, _ = lag(date(2000, 2, 29), startdato="01.01.2018")
    assert resultat.start == date(2018, 3, 1)


def test_stillingsprosent_uten_tall():
    resultat, meldinger = lag(stillingsprosent="deltid")
    assert resultat.stillingsprosent is None
    assert meldinger == ["Kunne ikke lese stillingsprosent"]


def test_stillingsprosent_med_komma():
    assert lag(stillingsprosent="37,5 %")[0].stillingsprosent == 37.5


def test_manglende_stillingsprosent():
    resultat, meldinger = lag(stillingsprosent=Felt(None, 0.0))
    assert resultat.stillingsprosent is None
    assert meldinger == ["Stillingsprosent mangler"]


def test_manglende_sluttdato_med_start_for_18_aar():
    resultat, meldinger = lag(
        date(1998, 6, 20), startdato="01.01.2000", sluttdato=Felt(None, 0.0)
    )
    assert (resultat.start, resultat.slutt) == (date(2016, 6, 20), None)
    assert meldinger == [
        "Sluttdato mangler",
        "Startdato flyttet til 18-årsdagen 20.06.2016",
    ]


def test_manglende_arbeidsgiver_blir_ukjent():
    assert lag(arbeidsgiver=Felt(None, 0.0))[0].arbeidsgiver == "ukjent"


def test_bare_ulikt_navn_flagges():
    felt = {"navn": Felt("KARI NORDMANN", 1.0)}
    assert sjekk_navn("a.pdf", felt, "Kari Nordmann") == []
    assert len(sjekk_navn("a.pdf", felt, "Ola Nordmann")) == 1


def test_overlapp_flagges_med_begge_filer():
    flagg = finn_overlapp(
        [
            periode(date(2019, 1, 1), date(2019, 6, 30), "a.pdf"),
            periode(date(2019, 6, 30), date(2019, 12, 31), "b.pdf"),
        ]
    )
    assert [f.fil for f in flagg] == ["a.pdf, b.pdf"]


def test_perioder_etter_hverandre_overlapper_ikke():
    perioder = [
        periode(date(2019, 1, 1), date(2019, 6, 30), "a.pdf"),
        periode(date(2019, 7, 1), date(2019, 12, 31), "b.pdf"),
    ]
    assert finn_overlapp(perioder) == []


def test_periode_uten_sluttdato_regnes_som_pagaende():
    perioder = [
        periode(date(2019, 1, 1), None, "a.pdf"),
        periode(date(2024, 1, 1), date(2024, 6, 30), "b.pdf"),
    ]
    assert len(finn_overlapp(perioder)) == 1


def test_samme_arbeidsgiver_med_ulik_startdato_og_overlapp():
    flagg = finn_overlapp(
        [
            periode(date(2019, 1, 1), date(2019, 6, 30), "a.pdf", "Lia AS"),
            periode(date(2019, 2, 1), date(2019, 6, 30), "b.pdf", "LIA as"),
        ]
    )
    assert [f.melding for f in flagg] == [
        "Periodene overlapper i tid",
        "Samme arbeidsgiver, men ulik startdato",
    ]


def test_samme_arbeidsgiver():
    assert samme_arbeidsgiver("Lia AS", "Nærbutikken Lia AS")
    assert samme_arbeidsgiver("NÆRBUTIKKEN LIA AS", "lia as")
    assert not samme_arbeidsgiver("Lia AS", "Solstua barnehage")


def test_vikariater_uten_overlapp_flagges_ikke():
    perioder = [
        periode(date(2018, 1, 1), date(2018, 6, 30), "a.pdf", "Lia AS"),
        periode(date(2019, 1, 1), date(2019, 6, 30), "b.pdf", "Lia AS"),
    ]
    assert finn_overlapp(perioder) == []
    assert finn_motstrid(perioder) == []


def test_ukjent_arbeidsgiver_gir_bare_overlappflagg():
    flagg = finn_overlapp(
        [
            periode(date(2019, 1, 1), date(2019, 6, 30), "a.pdf", "ukjent"),
            periode(date(2019, 6, 1), date(2019, 12, 31), "b.pdf", "ukjent"),
        ]
    )
    assert [f.melding for f in flagg] == ["Periodene overlapper i tid"]


def test_perioder_som_berorer_hverandre_slaas_sammen():
    perioder = [
        periode(date(2019, 1, 15), date(2019, 1, 31)),
        periode(date(2019, 2, 1), date(2019, 2, 14)),
    ]
    assert regn_maaneder(perioder) == 1


def test_tre_aar_gir_36_maaneder():
    assert regn_maaneder([periode(date(2016, 8, 1), date(2019, 7, 31))]) == 36


def test_bare_hele_maaneder_telles():
    assert regn_maaneder([periode(date(2019, 1, 15), date(2019, 3, 13))]) == 1


def test_periode_uten_sluttdato_telles_ikke():
    assert regn_maaneder([periode(date(2019, 1, 1), None)]) == 0


def test_overlapp_telles_bare_en_gang():
    perioder = [
        periode(date(2019, 1, 1), date(2019, 12, 31)),
        periode(date(2019, 7, 1), date(2020, 6, 30)),
        periode(date(2019, 2, 1), date(2019, 3, 31)),
    ]
    assert regn_maaneder(perioder) == 18


def avvik(start="01.09.2019", slutt="30.06.2021", oppgitt_slutt=date(2021, 6, 30)):
    """Sammenligner attestdatoene med en ansatt som oppga september 2019 som start."""
    felt = {"startdato": Felt(start, 1.0), "sluttdato": Felt(slutt, 1.0)}
    oppgitt = Egenerklaering("Lia AS", date(2019, 9, 1), oppgitt_slutt)
    return [f.melding for f in sammenlign_egenerklaering("a.pdf", felt, oppgitt)]


def test_ingen_avvik():
    assert avvik() == []


def test_samme_maaned_med_ulik_dag_gir_ikke_flagg():
    assert avvik(start="15.09.2019", slutt="01.06.2021") == []


def test_avvik_i_startdato():
    assert avvik(start="01.06.2019") == [
        "Den ansatte oppga startdato 09.2019, attesten sier 06.2019"
    ]


def test_avvik_i_sluttdato():
    assert avvik(slutt="30.06.2022") == [
        "Den ansatte oppga sluttdato 06.2021, attesten sier 06.2022"
    ]


def test_sluttdato_bare_fra_den_ansatte():
    assert avvik(slutt=None) == [
        "Den ansatte oppga sluttdato 06.2021, men attesten har ingen"
    ]


def test_sluttdato_bare_i_attesten():
    assert avvik(oppgitt_slutt=None) == [
        "Den ansatte oppga ingen sluttdato, attesten sier 06.2021"
    ]


def mangler(oppgitt_slutt, **endringer):
    """Mangler i en attest uten sluttdato, med endringene i argumentene."""
    verdier = {
        "navn": "Kari Nordmann",
        "arbeidsgiver": "Lia AS",
        "startdato": "01.09.2019",
        "sluttdato": None,
        "stillingsprosent": "60",
    } | endringer
    felt = {navn: Felt(verdi, 1.0) for navn, verdi in verdier.items()}
    oppgitt = Egenerklaering("Lia AS", date(2019, 9, 1), oppgitt_slutt)
    return finn_mangler(felt, oppgitt)


def test_manglende_sluttdato_meldes_naar_den_ansatte_oppga_en():
    assert mangler(date(2021, 6, 30)) == [
        "Vi fant ingen sluttdato i denne attesten"
    ]


def test_manglende_sluttdato_meldes_ikke_for_paagaaende_jobb():
    assert mangler(None) == []


def test_mangler_viser_ikke_avvik():
    assert mangler(None, startdato="01.01.2000", sluttdato="30.06.2021") == []


def test_ulesbar_verdi_meldes():
    assert mangler(None, startdato="1. mars 2013") == [
        "Vi klarte ikke å lese startdato i denne attesten"
    ]
