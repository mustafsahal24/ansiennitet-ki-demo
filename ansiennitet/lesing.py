"""Henter tekst fra PDF."""

from pathlib import Path
from typing import BinaryIO

from pypdf import PdfReader


def les_tekst(sti: str | Path | BinaryIO) -> str:
    """Henter og samler teksten fra alle sidene i en PDF (filsti eller filobjekt)."""
    reader = PdfReader(sti)
    return "\n".join(side.extract_text() or "" for side in reader.pages)


def har_tekst(tekst: str) -> bool:
    """True hvis teksten har minst 20 tegn som ikke er mellomrom.

    False betyr at PDF-en trolig er skannet og må til tekstgjenkjenning senere.
    """
    return len(tekst.replace(" ", "").strip()) >= 20
