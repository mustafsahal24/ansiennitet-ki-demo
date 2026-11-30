from pathlib import Path

import pytest

from ansiennitet import uthenting
from ansiennitet.models import Flagg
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
    [("Kari Nordmann", 99), ("Ola Nordmann", 69), ("Sara Testesen", 98)],
)
def test_maaneder_med_ki(uten_nett, person, maaneder):
    assert behandle_testattester(person, bruk_ki=True).maaneder == maaneder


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
