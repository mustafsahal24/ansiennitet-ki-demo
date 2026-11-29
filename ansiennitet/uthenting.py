"""Finner feltene i teksten fra en attest (regelbasert nå, Foundry senere)."""

import re

from ansiennitet.models import FELTNAVN, Felt

# Ledetekstene i standardoppsettet. Andre oppsett gjenkjennes bevisst ikke.
LEDETEKSTER = {
    "navn": "Navn:",
    "arbeidsgiver": "Arbeidsgiver:",
    "startdato": "Ansatt fra:",
    "sluttdato": "Ansatt til:",
    "stillingsprosent": "Stillingsprosent:",
}


def hent_felt_regelbasert(tekst: str) -> dict[str, Felt]:
    """Henter alle feltene i FELTNAVN fra en tekst med standardoppsett."""
    return {navn: _finn_felt(tekst, LEDETEKSTER[navn]) for navn in FELTNAVN}


def _finn_felt(tekst: str, ledetekst: str) -> Felt:
    treff = re.search(rf"^{ledetekst}[ \t]*(\S.*)$", tekst, re.MULTILINE)
    if treff is None:
        return Felt(verdi=None, sikkerhet=0.0)
    return Felt(verdi=treff[1].strip(), sikkerhet=1.0, kilde=treff[0].strip())
