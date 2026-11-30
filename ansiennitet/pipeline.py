"""Kobler stegene sammen."""

import json
from datetime import date
from io import BytesIO
from pathlib import Path

from azure.core.exceptions import (
    HttpResponseError,
    ServiceRequestError,
    ServiceResponseError,
)

from ansiennitet.lesing import har_tekst, les_innhold, les_tekst
from ansiennitet.models import Beslutningsgrunnlag, Egenerklaering, Felt, Flagg
from ansiennitet.regler import (
    FOR_18_AAR,
    finn_motstrid,
    finn_overlapp,
    finn_ventearsaker,
    lag_periode,
    regn_maaneder,
    sammenlign_egenerklaering,
    sjekk_navn,
)
from ansiennitet.uthenting import hent_felt_foundry, hent_felt_regelbasert

DATAMAPPE = Path(__file__).parent.parent / "data"
TESTATTESTMAPPE = DATAMAPPE / "testattester"
BILDEFORMATER = (".jpg", ".jpeg", ".png")
# Nettverksfeil og feilsvar fra tjenesten.
AZURE_FEIL = (HttpResponseError, ServiceRequestError, ServiceResponseError)


def les_fodselsdatoer() -> dict[str, date]:
    """Leser fødselsdatoene fra det fiktive HR-registeret."""
    hr = _les_json("hr_fiktiv.json")
    return {person: date.fromisoformat(dato) for person, dato in hr.items()}


def les_testerklaeringer() -> dict[str, Egenerklaering]:
    """Leser egenerklæringene som hører til testattestene (filnavn som nøkkel)."""
    return {
        filnavn: Egenerklaering(
            arbeidsgiver=oppgitt["arbeidsgiver"],
            start=date.fromisoformat(oppgitt["startdato"]),
            slutt=date.fromisoformat(oppgitt["sluttdato"])
            if oppgitt["sluttdato"]
            else None,
        )
        for filnavn, oppgitt in _les_json("egenerklaeringer_test.json").items()
    }


def behandle(
    person: str,
    fodselsdato: date,
    filer: list[tuple[str, object]],
    bruk_ki: bool = True,
    egenerklaeringer: dict[str, Egenerklaering] | None = None,
) -> Beslutningsgrunnlag:
    """Lager beslutningsgrunnlaget av (filnavn, filsti eller filobjekt)-par."""
    egenerklaeringer = egenerklaeringer or {}
    perioder, flagg, dokumenter, metode = [], [], {}, {}
    venter, telles_ikke = {}, {}
    for filnavn, kilde in filer:
        try:
            felt, brukt = _hent_felt(
                filnavn, les_innhold(kilde), bruk_ki, _er_testattest(kilde)
            )
        except AZURE_FEIL:
            melding = "KI-tjenesten svarte ikke. Dokumentet må leses manuelt"
            flagg.append(Flagg(filnavn, melding))
            venter[filnavn] = ["KI-tjenesten svarte ikke"]
            continue
        if felt is None:
            melding = "Dokumentet ser skannet ut og må leses med KI"
            flagg.append(Flagg(filnavn, melding))
            venter[filnavn] = ["dokumentet kunne ikke leses"]
            continue
        periode, periodeflagg = lag_periode(filnavn, felt, fodselsdato)
        if periode:
            perioder.append(periode)
        if aarsaker := finn_ventearsaker(periodeflagg):
            venter[filnavn] = aarsaker
        if Flagg(filnavn, FOR_18_AAR) in periodeflagg:
            telles_ikke[filnavn] = ["hele perioden er før fylte 18 år"]
        flagg += periodeflagg + sjekk_navn(filnavn, felt, person)
        if filnavn in egenerklaeringer:
            oppgitt = egenerklaeringer[filnavn]
            flagg += sammenlign_egenerklaering(filnavn, felt, oppgitt)
        dokumenter[filnavn] = felt
        metode[filnavn] = brukt
    flagg += finn_overlapp(perioder)
    motstrid = finn_motstrid(perioder)
    for periode in motstrid:
        venter.setdefault(periode.fil, []).append("motstrid")
    maaneder = regn_maaneder([p for p in perioder if p not in motstrid])
    return Beslutningsgrunnlag(
        person, perioder, flagg, maaneder, dokumenter, metode, venter, telles_ikke
    )


def _les_json(filnavn: str) -> dict:
    return json.loads((DATAMAPPE / filnavn).read_text(encoding="utf-8"))


def _er_testattest(kilde: object) -> bool:
    """Opplastede filer er filobjekter og regnes aldri som testattester."""
    if not isinstance(kilde, (str, Path)):
        return False
    return Path(kilde).resolve().parent == TESTATTESTMAPPE.resolve()


def _hent_felt(
    filnavn: str, innhold: bytes, bruk_ki: bool, er_testattest: bool
) -> tuple[dict[str, Felt] | None, str]:
    """Feltene og metoden som ble brukt. Ingen felt hvis vanlig kode ikke kan lese."""
    er_bilde = filnavn.lower().endswith(BILDEFORMATER)
    tekst = "" if er_bilde else les_tekst(BytesIO(innhold))
    felt = hent_felt_regelbasert(tekst) if har_tekst(tekst) else None
    mangler_noe = felt is None or any(f.verdi is None for f in felt.values())
    if bruk_ki and mangler_noe:
        return hent_felt_foundry(filnavn, innhold, er_testattest), "KI"
    return felt, "Vanlig kode"
