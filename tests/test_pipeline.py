from datetime import date
from io import BytesIO
from pathlib import Path

import pytest

from ansiennitet import pipeline, uthenting
from ansiennitet.models import Felt, Flagg
from ansiennitet.pipeline import behandle, les_fodselsdatoer, les_testerklaeringer

ATTESTER = Path(__file__).parent.parent / "data" / "testattester"


def behandle_testattester(person, bruk_ki):
    fornavn = person.split()[0].lower()
    filer = [(sti.name, sti) for sti in sorted(ATTESTER.glob(f"{fornavn}_*"))]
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
        for fil, (arbeidsgiver, start, slutt) in dokumenter.items():
            verdier = {
                "navn": "Test Person",
                "arbeidsgiver": arbeidsgiver,
                "startdato": start,
                "sluttdato": slutt,
                "stillingsprosent": "100",
            }
            felt[fil] = {navn: Felt(verdi, 1.0) for navn, verdi in verdier.items()}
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
