"""Kobler stegene sammen."""

import json
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import BinaryIO

from azure.core.exceptions import (
    HttpResponseError,
    ServiceRequestError,
    ServiceResponseError,
)

from ansiennitet.lesing import har_tekst, les_tekst
from ansiennitet.models import Beslutningsgrunnlag, Felt, Flagg
from ansiennitet.regler import finn_overlapp, lag_periode, regn_maaneder, sjekk_navn
from ansiennitet.uthenting import hent_felt_foundry, hent_felt_regelbasert

HR_FIL = Path(__file__).parent.parent / "data" / "hr_fiktiv.json"
BILDEFORMATER = (".jpg", ".jpeg", ".png")
# Nettverksfeil og feilsvar fra tjenesten.
AZURE_FEIL = (HttpResponseError, ServiceRequestError, ServiceResponseError)


def les_fodselsdatoer() -> dict[str, date]:
    """Leser fødselsdatoene fra det fiktive HR-registeret."""
    hr = json.loads(HR_FIL.read_text(encoding="utf-8"))
    return {person: date.fromisoformat(dato) for person, dato in hr.items()}


def behandle(
    person: str,
    fodselsdato: date,
    filer: list[tuple[str, object]],
    bruk_ki: bool = True,
) -> Beslutningsgrunnlag:
    """Lager beslutningsgrunnlaget av (filnavn, filsti eller filobjekt)-par."""
    perioder, flagg, dokumenter, metode = [], [], {}, {}
    for filnavn, kilde in filer:
        try:
            felt, brukt = _hent_felt(filnavn, _les_innhold(kilde), bruk_ki)
        except AZURE_FEIL:
            melding = "KI-tjenesten svarte ikke. Dokumentet må leses manuelt"
            flagg.append(Flagg(filnavn, melding))
            continue
        if felt is None:
            melding = "Dokumentet ser skannet ut og må leses med KI"
            flagg.append(Flagg(filnavn, melding))
            continue
        periode, periodeflagg = lag_periode(filnavn, felt, fodselsdato)
        if periode:
            perioder.append(periode)
        flagg += periodeflagg + sjekk_navn(filnavn, felt, person)
        dokumenter[filnavn] = felt
        metode[filnavn] = brukt
    flagg += finn_overlapp(perioder)
    maaneder = regn_maaneder(perioder)
    return Beslutningsgrunnlag(person, perioder, flagg, maaneder, dokumenter, metode)


def _les_innhold(kilde: str | Path | BinaryIO) -> bytes:
    if isinstance(kilde, (str, Path)):
        return Path(kilde).read_bytes()
    kilde.seek(0)
    return kilde.read()


def _hent_felt(
    filnavn: str, innhold: bytes, bruk_ki: bool
) -> tuple[dict[str, Felt] | None, str]:
    """Feltene og metoden som ble brukt. Ingen felt hvis vanlig kode ikke kan lese."""
    er_bilde = filnavn.lower().endswith(BILDEFORMATER)
    tekst = "" if er_bilde else les_tekst(BytesIO(innhold))
    felt = hent_felt_regelbasert(tekst) if har_tekst(tekst) else None
    mangler_noe = felt is None or any(f.verdi is None for f in felt.values())
    if bruk_ki and mangler_noe:
        return hent_felt_foundry(filnavn, innhold), "KI"
    return felt, "Vanlig kode"
