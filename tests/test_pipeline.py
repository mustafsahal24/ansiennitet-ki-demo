from pathlib import Path

import pytest

from ansiennitet.models import Flagg
from ansiennitet.pipeline import behandle, les_fodselsdatoer

ATTESTER = Path(__file__).parent.parent / "data" / "testattester"


def behandle_testattester(person):
    fornavn = person.split()[0].lower()
    filer = [(sti.name, sti) for sti in sorted(ATTESTER.glob(f"{fornavn}_*"))]
    return behandle(person, les_fodselsdatoer()[person], filer)


def test_kari():
    assert behandle_testattester("Kari Nordmann").maaneder == 36


def test_ola():
    assert behandle_testattester("Ola Nordmann").maaneder == 24


def test_sara():
    assert behandle_testattester("Sara Testesen").maaneder == 74


@pytest.mark.parametrize(
    "person, fil",
    [
        ("Kari Nordmann", "kari_03.pdf"),
        ("Kari Nordmann", "kari_04.jpg"),
        ("Ola Nordmann", "ola_09.pdf"),
        ("Sara Testesen", "sara_14.pdf"),
    ],
)
def test_skannet_dokument_flagges(person, fil):
    flagg = behandle_testattester(person).flagg
    assert Flagg(fil, "Dokumentet ser skannet ut og må leses med KI") in flagg
