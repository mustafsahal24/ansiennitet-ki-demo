from pathlib import Path

from ansiennitet.pipeline import behandle, les_fodselsdatoer

ATTESTER = Path(__file__).parent.parent / "data" / "testattester"


def maaneder(person):
    fornavn = person.split()[0].lower()
    filer = [(sti.name, sti) for sti in sorted(ATTESTER.glob(f"{fornavn}_*.pdf"))]
    return behandle(person, les_fodselsdatoer()[person], filer).maaneder


def test_kari():
    assert maaneder("Kari Nordmann") == 36


def test_ola():
    assert maaneder("Ola Nordmann") == 24


def test_sara():
    assert maaneder("Sara Testesen") == 74
