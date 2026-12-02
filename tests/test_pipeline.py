from copy import deepcopy
from datetime import date
from io import BytesIO

import pytest

from ansiennitet import pipeline, uthenting
from ansiennitet.models import Avklaring, Felt, Flagg
from ansiennitet.pipeline import (
    avklar,
    behandle,
    finn_testattester,
    les_fodselsdatoer,
    les_testerklaeringer,
)


def behandle_testattester(person, bruk_ki):
    filer = finn_testattester(person)
    fodselsdato = les_fodselsdatoer()[person]
    return behandle(person, fodselsdato, filer, bruk_ki, les_testerklaeringer())


@pytest.fixture
def uten_nett(monkeypatch):
    """Bare lagrede svar fra Foundry er tillatt."""

    def nekt(innhold):
        pytest.fail("Mangler lagret svar, og testen får ikke kalle Foundry")

    monkeypatch.setattr(uthenting, "_kall_foundry", nekt)


@pytest.mark.parametrize(
    "person, maaneder",
    [("Kari Nordmann", 36), ("Ola Nordmann", 24), ("Sara Testesen", 74)],
)
def test_maaneder_uten_ki(person, maaneder):
    assert behandle_testattester(person, bruk_ki=False).maaneder == maaneder


@pytest.mark.parametrize(
    "person, maaneder",
    [("Kari Nordmann", 77), ("Ola Nordmann", 69), ("Sara Testesen", 98)],
)
def test_maaneder_med_ki(uten_nett, person, maaneder):
    assert behandle_testattester(person, bruk_ki=True).maaneder == maaneder


@pytest.fixture
def behandle_perioder(monkeypatch):
    """Kjører behandle på oppdiktede dokumenter: (arbeidsgiver, start, slutt)."""

    def kjor(**dokumenter):
        felt = {}
        for fil, (arbeidsgiver, start, slutt, *prosent) in dokumenter.items():
            verdier = {
                "navn": "Test Person",
                "arbeidsgiver": arbeidsgiver,
                "startdato": start,
                "sluttdato": slutt,
                "stillingsprosent": prosent[0] if prosent else "100",
            }
            felt[fil] = {
                navn: verdi if isinstance(verdi, Felt) else Felt(verdi, 1.0)
                for navn, verdi in verdier.items()
            }
        monkeypatch.setattr(
            pipeline, "_hent_felt", lambda fil, *_: (felt[fil], "Vanlig kode")
        )
        filer = [(fil, BytesIO()) for fil in dokumenter]
        return behandle("Test Person", date(1990, 1, 1), filer)

    return kjor


def test_motstrid_holder_begge_perioder_utenfor(behandle_perioder):
    grunnlag = behandle_perioder(
        a=("Lia AS", "01.01.2019", "30.06.2019"),
        b=("Lia AS", "01.02.2019", "31.12.2019"),
        c=("Solstua", "01.01.2021", "31.03.2021"),
    )
    assert grunnlag.maaneder == 3
    assert grunnlag.venter == {"a": ["motstrid"], "b": ["motstrid"]}


def test_overlapp_mellom_ulike_arbeidsgivere_telles(behandle_perioder):
    grunnlag = behandle_perioder(
        a=("Lia AS", "01.01.2019", "30.06.2019"),
        b=("Solstua", "01.02.2019", "31.12.2019"),
    )
    assert grunnlag.maaneder == 12
    assert grunnlag.venter == {}


def test_ikke_forelopig_naar_bare_perioden_for_18_er_utelatt(behandle_perioder):
    grunnlag = behandle_perioder(
        a=("Lia AS", "01.01.2005", "30.06.2005"),
        b=("Solstua", "01.01.2019", "31.12.2019"),
    )
    assert grunnlag.venter == {}
    assert grunnlag.telles_ikke == {"a": ["hele perioden er før fylte 18 år"]}


def test_forelopig_naar_sluttdato_mangler(behandle_perioder):
    grunnlag = behandle_perioder(a=("Lia AS", "01.01.2019", None))
    assert grunnlag.venter == {"a": ["sluttdato mangler"]}


def test_sara_faar_avviksflagg(uten_nett):
    flagg = behandle_testattester("Sara Testesen", bruk_ki=True).flagg
    melding = "Den ansatte oppga startdato 06.2023, attesten sier 09.2023"
    assert flagg == [Flagg("sara_13.pdf", melding)]


@pytest.mark.parametrize(
    "person, fil, metode",
    [
        ("Sara Testesen", "sara_15.pdf", "Vanlig kode"),
        ("Kari Nordmann", "kari_04.jpg", "KI"),
    ],
)
def test_metode(uten_nett, person, fil, metode):
    assert behandle_testattester(person, bruk_ki=True).metode[fil] == metode


@pytest.mark.parametrize(
    "person, fil",
    [
        ("Kari Nordmann", "kari_03.pdf"),
        ("Kari Nordmann", "kari_04.jpg"),
        ("Ola Nordmann", "ola_09.pdf"),
        ("Sara Testesen", "sara_14.pdf"),
    ],
)
def test_skannet_dokument_flagges_uten_ki(person, fil):
    flagg = behandle_testattester(person, bruk_ki=False).flagg
    assert Flagg(fil, "Dokumentet ser skannet ut og må leses med KI") in flagg


def medregn(start=None, slutt=None):
    return Avklaring(True, slutt, "Fiktiv begrunnelse", start)


IKKE_MEDREGN = Avklaring(False, None, "Fiktiv begrunnelse")


@pytest.fixture
def kari(uten_nett):
    return behandle_testattester("Kari Nordmann", bruk_ki=True)


def test_avklaring_med_kari_02(kari):
    avklart = avklar(kari, {"kari_02.pdf": medregn(), "kari_05.pdf": IKKE_MEDREGN})
    assert avklart.maaneder == 99
    assert avklart.venter == {}
    assert avklart.telles_ikke["kari_05.pdf"] == ["Fiktiv begrunnelse"]
    # Samme perioder i samme rekkefølge, så ingen flagg dukker opp to ganger.
    assert [p.fil for p in avklart.perioder] == [p.fil for p in kari.perioder]
    assert avklart.flagg == kari.flagg


def test_begge_ikke_medregnet(kari):
    avklaringer = {"kari_02.pdf": IKKE_MEDREGN, "kari_05.pdf": IKKE_MEDREGN}
    avklart = avklar(kari, avklaringer)
    assert (avklart.maaneder, avklart.venter) == (77, {})


def test_begge_medregnet_teller_overlappen_en_gang(kari):
    slutt = date(2021, 6, 30)
    avklaringer = {"kari_02.pdf": medregn(), "kari_05.pdf": medregn(slutt=slutt)}
    # kari_05 (15.08.2019-30.06.2021) dekker hele kari_02 og gir 22 måneder.
    # 36 (kari_01) + 22 + 41 (kari_03) = 99.
    assert avklar(kari, avklaringer).maaneder == 99


def test_uavklart_dokument_venter_fortsatt(kari):
    avklart = avklar(kari, {"kari_02.pdf": medregn()})
    assert avklart.venter == {"kari_05.pdf": ["sluttdato mangler", "motstrid"]}
    assert avklart.maaneder == 99


def test_avklaring_endrer_ikke_det_opprinnelige(kari):
    foer = deepcopy(kari)
    avklar(kari, {"kari_02.pdf": medregn(), "kari_05.pdf": IKKE_MEDREGN})
    assert kari == foer


@pytest.mark.parametrize(
    "avklaring, melding",
    [
        (medregn(slutt=date(2019, 1, 1)), "sluttdato er før startdato"),
        (medregn(slutt=date(2099, 1, 1)), "sluttdato er frem i tid"),
        (medregn(), "sluttdato mangler"),
        (Avklaring(False, None, "  "), "begrunnelse mangler"),
    ],
)
def test_ugyldig_avklaring_gir_feil(kari, avklaring, melding):
    with pytest.raises(ValueError, match=melding):
        avklar(kari, {"kari_05.pdf": avklaring})


def test_ikke_lest_dokument_medregnes_med_datoer_fra_saksbehandler():
    kari = behandle_testattester("Kari Nordmann", bruk_ki=False)
    avklaring = medregn(date(2021, 8, 1), date(2024, 12, 31))
    avklart = avklar(kari, {"kari_03.pdf": avklaring})
    assert avklart.maaneder == kari.maaneder + 41


def test_avklart_periode_foer_18_aar_telles_ikke():
    kari = behandle_testattester("Kari Nordmann", bruk_ki=False)
    avklaring = medregn(date(2008, 1, 1), date(2008, 12, 31))
    avklart = avklar(kari, {"kari_03.pdf": avklaring})
    assert avklart.maaneder == kari.maaneder
    assert avklart.telles_ikke["kari_03.pdf"] == ["hele perioden er før fylte 18 år"]


def test_ny_motstrid_etter_avklaring_venter(behandle_perioder):
    grunnlag = behandle_perioder(
        a=("Lia AS", "01.01.2019", "30.06.2019"),
        b=("Lia AS", None, "31.12.2019"),
    )
    avklart = avklar(grunnlag, {"b": medregn(start=date(2019, 2, 1))})
    assert avklart.venter == {"a": ["motstrid"]}
    assert avklart.maaneder == 11


def usikker(verdi):
    return Felt(verdi, 0.5)


@pytest.mark.parametrize(
    "start, slutt, aarsak",
    [
        (usikker("01.01.2019"), "30.06.2019", "startdato er usikker"),
        ("01.01.2019", usikker("30.06.2019"), "sluttdato er usikker"),
    ],
)
def test_usikker_dato_venter(behandle_perioder, start, slutt, aarsak):
    grunnlag = behandle_perioder(
        a=("Lia AS", start, slutt),
        b=("Solstua", "01.01.2021", "31.03.2021"),
    )
    assert grunnlag.venter == {"a": [aarsak]}
    assert grunnlag.maaneder == 3


def test_usikker_stillingsprosent_venter_ikke(behandle_perioder):
    grunnlag = behandle_perioder(
        a=("Lia AS", "01.01.2019", "30.06.2019", usikker("60"))
    )
    assert (grunnlag.venter, grunnlag.maaneder) == ({}, 6)


@pytest.mark.parametrize(
    "dato, maaneder", [(date(2019, 3, 1), 10), (date(2019, 1, 1), 12)]
)
def test_usikker_startdato_rettes_eller_bekreftes(behandle_perioder, dato, maaneder):
    grunnlag = behandle_perioder(a=("Lia AS", usikker("01.01.2019"), "31.12.2019"))
    avklart = avklar(grunnlag, {"a": medregn(start=dato)})
    assert (avklart.venter, avklart.maaneder) == ({}, maaneder)


def test_usikker_dato_maa_fylles_inn_for_aa_medregne(behandle_perioder):
    grunnlag = behandle_perioder(a=("Lia AS", usikker("01.01.2019"), "31.12.2019"))
    with pytest.raises(ValueError, match="startdato er usikker"):
        avklar(grunnlag, {"a": medregn()})


def test_usikker_dato_kan_ikke_avvise_paa_alder(behandle_perioder):
    grunnlag = behandle_perioder(a=("Lia AS", "01.01.2007", usikker("31.12.2007")))
    assert grunnlag.telles_ikke == {}
    avklart = avklar(grunnlag, {"a": medregn(slutt=date(2008, 12, 31))})
    assert (avklart.telles_ikke, avklart.maaneder) == ({}, 12)
