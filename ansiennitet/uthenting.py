"""Finner feltene i en attest, regelbasert eller med Foundry."""

import hashlib
import json
import os
import re
from datetime import date
from functools import cache
from pathlib import Path

from azure.ai.contentunderstanding import ContentUnderstandingClient
from azure.core.credentials import AzureKeyCredential
from dotenv import load_dotenv

from ansiennitet.models import FELTNAVN, Felt

ROTMAPPE = Path(__file__).parent.parent
SVARMAPPE = ROTMAPPE / "data" / "foundry_svar"
MILJOVARIABLER = ("CU_ENDPOINT", "CU_KEY", "CU_ANALYZER_ID")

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


def hent_felt_foundry(
    filnavn: str, innhold: bytes, lagre_paa_disk: bool = False
) -> dict[str, Felt]:
    """Henter alle feltene i FELTNAVN fra et dokument med Foundry.

    Bare testattester lagres på disk. For andre filer brukes et lagret svar hvis
    innholdet finnes fra før, ellers huskes det nye svaret kun i minnet.
    """
    if lagre_paa_disk:
        svar = _hent_svar_fra_disk(filnavn, innhold)
    else:
        svar = _finn_lagret_svar(innhold) or _hent_svar_fra_minnet(innhold)
    funnet = svar["result"]["contents"][0].get("fields", {})
    return {navn: _tolk_foundry_felt(funnet.get(navn, {})) for navn in FELTNAVN}


def _finn_felt(tekst: str, ledetekst: str) -> Felt:
    treff = re.search(rf"^{ledetekst}[ \t]*(\S.*)$", tekst, re.MULTILINE)
    if treff is None:
        return Felt(verdi=None, sikkerhet=0.0)
    return Felt(verdi=treff[1].strip(), sikkerhet=1.0, kilde=treff[0].strip())


def _kontrollsum(innhold: bytes) -> str:
    return hashlib.sha256(innhold).hexdigest()[:8]


def _les_svar(sti: Path) -> dict:
    return json.loads(sti.read_text(encoding="utf-8"))


def _finn_lagret_svar(innhold: bytes) -> dict | None:
    """Et lagret svar for samme innhold, uansett filnavn."""
    treff = sorted(SVARMAPPE.glob(f"*_{_kontrollsum(innhold)}.json"))
    return _les_svar(treff[0]) if treff else None


@cache
def _hent_svar_fra_minnet(innhold: bytes) -> dict:
    """Samme innhold sendes bare én gang så lenge programmet kjører."""
    return _kall_foundry(innhold)


def _hent_svar_fra_disk(filnavn: str, innhold: bytes) -> dict:
    """Bruker det lagrede svaret for dokumentet, eller henter og lagrer et nytt."""
    sti = SVARMAPPE / f"{filnavn}_{_kontrollsum(innhold)}.json"
    if sti.exists():
        return _les_svar(sti)
    svar = _kall_foundry(innhold)
    SVARMAPPE.mkdir(parents=True, exist_ok=True)
    sti.write_text(json.dumps(svar, ensure_ascii=False, indent=2), encoding="utf-8")
    return svar


def _kall_foundry(innhold: bytes) -> dict:
    load_dotenv(ROTMAPPE / ".env")
    mangler = [navn for navn in MILJOVARIABLER if not os.getenv(navn)]
    if mangler:
        raise RuntimeError(
            f"Kan ikke kalle Foundry: {', '.join(mangler)} mangler i .env, "
            "og det finnes ikke noe lagret svar for dokumentet."
        )
    klient = ContentUnderstandingClient(
        os.environ["CU_ENDPOINT"], AzureKeyCredential(os.environ["CU_KEY"])
    )
    # cls gir hele svaret som JSON, ikke bare resultatdelen.
    return klient.begin_analyze_binary(
        os.environ["CU_ANALYZER_ID"],
        innhold,
        processing_location="geography",
        cls=lambda respons, *_: respons.http_response.json(),
    ).result()


def _tolk_foundry_felt(felt: dict) -> Felt:
    verdi = _verdi_som_tekst(felt)
    if verdi is None:
        return Felt(verdi=None, sikkerhet=0.0)
    kilde = _beskriv_kilde(felt.get("source", ""))
    return Felt(verdi=verdi, sikkerhet=felt.get("confidence", 0.0), kilde=kilde)


def _verdi_som_tekst(felt: dict) -> str | None:
    """Skriver verdien slik reglene forventer den. None hvis den mangler."""
    if "valueDate" in felt:
        return f"{date.fromisoformat(felt['valueDate']):%d.%m.%Y}"
    if "valueNumber" in felt:
        return str(felt["valueNumber"]).removesuffix(".0")
    return felt.get("valueString") or None


def _beskriv_kilde(source: str) -> str:
    """Gjør posisjoner som D(1,x,y,...) om til sidetall."""
    sider = sorted({int(side) for side in re.findall(r"D\((\d+),", source)})
    if not sider:
        return "Sted ikke oppgitt"
    return f"Side {', '.join(map(str, sider))}"
