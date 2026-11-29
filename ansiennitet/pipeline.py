"""Kobler stegene sammen."""

import json
from datetime import date
from pathlib import Path

from ansiennitet.lesing import har_tekst, les_tekst
from ansiennitet.models import Beslutningsgrunnlag, Flagg
from ansiennitet.regler import finn_overlapp, lag_periode, regn_maaneder, sjekk_navn
from ansiennitet.uthenting import hent_felt_regelbasert

HR_FIL = Path(__file__).parent.parent / "data" / "hr_fiktiv.json"
BILDEFORMATER = (".jpg", ".jpeg", ".png")


def les_fodselsdatoer() -> dict[str, date]:
    """Leser fødselsdatoene fra det fiktive HR-registeret."""
    hr = json.loads(HR_FIL.read_text(encoding="utf-8"))
    return {person: date.fromisoformat(dato) for person, dato in hr.items()}


def behandle(
    person: str,
    fodselsdato: date,
    filer: list[tuple[str, object]],
    uthenter=hent_felt_regelbasert,
) -> Beslutningsgrunnlag:
    """Lager beslutningsgrunnlaget av (filnavn, filsti eller filobjekt)-par."""
    perioder, flagg, dokumenter = [], [], {}
    for filnavn, kilde in filer:
        er_bilde = filnavn.lower().endswith(BILDEFORMATER)
        tekst = "" if er_bilde else les_tekst(kilde)
        if not har_tekst(tekst):
            melding = "Dokumentet ser skannet ut og må leses med KI"
            flagg.append(Flagg(filnavn, melding))
            continue
        felt = uthenter(tekst)
        periode, periodeflagg = lag_periode(filnavn, felt, fodselsdato)
        if periode:
            perioder.append(periode)
        flagg += periodeflagg + sjekk_navn(filnavn, felt, person)
        dokumenter[filnavn] = felt
    flagg += finn_overlapp(perioder)
    maaneder = regn_maaneder(perioder)
    return Beslutningsgrunnlag(person, perioder, flagg, maaneder, dokumenter)
