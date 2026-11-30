"""Leser innhold og tekst fra dokumenter, og tegner PDF-sider som bilder."""

from pathlib import Path
from typing import BinaryIO

import pypdfium2
from PIL import Image
from pypdf import PdfReader


def les_innhold(kilde: str | Path | BinaryIO) -> bytes:
    """Leser hele filen, også fra et filobjekt som er lest fra før."""
    if isinstance(kilde, (str, Path)):
        return Path(kilde).read_bytes()
    kilde.seek(0)
    return kilde.read()


def les_tekst(sti: str | Path | BinaryIO) -> str:
    """Henter og samler teksten fra alle sidene i en PDF (filsti eller filobjekt)."""
    reader = PdfReader(sti)
    return "\n".join(side.extract_text() or "" for side in reader.pages)


def tegn_forste_side(innhold: bytes) -> tuple[Image.Image, int]:
    """Første side i en PDF som bilde, og antall sider i dokumentet."""
    pdf = pypdfium2.PdfDocument(innhold)
    return pdf[0].render(scale=2).to_pil(), len(pdf)


def har_tekst(tekst: str) -> bool:
    """True hvis teksten har minst 20 tegn som ikke er mellomrom.

    False betyr at PDF-en trolig er skannet og må til tekstgjenkjenning senere.
    """
    return len(tekst.replace(" ", "").strip()) >= 20
