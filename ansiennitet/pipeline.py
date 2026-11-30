"""Kobler stegene sammen."""

import json
import logging
import os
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

logger = logging.getLogger(__name__)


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


def finn_testattester(person: str) -> list[tuple[str, Path]]:
    """Testattestene til personen som (filnavn, filsti)-par."""
    fornavn = person.split()[0].lower()
    stier = sorted(TESTATTESTMAPPE.glob(f"{fornavn}_*"))
    return [(sti.name, sti) for sti in stier if sti.suffix in (".pdf", ".jpg")]


def les_med_vanlig_kode(filnavn: str, innhold: bytes) -> dict[str, Felt] | None:
    """Feltene vanlig kode finner. None for bilder og dokumenter uten tekst."""
    er_bilde = filnavn.lower().endswith(BILDEFORMATER)
    tekst = "" if er_bilde else les_tekst(BytesIO(innhold))
    return hent_felt_regelbasert(tekst) if har_tekst(tekst) else None


def behandle(
    person: str,
    fodselsdato: date,
    filer: list[tuple[str, object]],
    bruk_ki: bool = True,
    egenerklaeringer: dict[str, Egenerklaering] | None = None,
) -> Beslutningsgrunnlag:
    """Lager beslutningsgrunnlaget av (filnavn, filsti eller filobjekt)-par."""
    egenerklaeringer = egenerklaeringer or {}
    grunnlag = Beslutningsgrunnlag(person, perioder=[], flagg=[], maaneder=0)
    for filnavn, kilde in filer:
        felt = _les_fil(grunnlag, filnavn, kilde, bruk_ki)
        if felt is None:
            continue
        _vurder_fil(grunnlag, filnavn, felt, fodselsdato)
        if filnavn in egenerklaeringer:
            oppgitt = egenerklaeringer[filnavn]
            grunnlag.flagg += sammenlign_egenerklaering(filnavn, felt, oppgitt)
    _vurder_samlet(grunnlag)
    return grunnlag


def _les_fil(
    grunnlag: Beslutningsgrunnlag, filnavn: str, kilde: object, bruk_ki: bool
) -> dict[str, Felt] | None:
    """Henter feltene og noterer metoden. None hvis dokumentet ikke ble lest."""
    try:
        felt, metode = _hent_felt(
            filnavn, les_innhold(kilde), bruk_ki, _er_testattest(kilde)
        )
    except AZURE_FEIL as feil:
        _logg_azurefeil(feil)
        melding = "KI-tjenesten svarte ikke. Dokumentet må leses manuelt"
        _utsett(grunnlag, filnavn, melding, "KI-tjenesten svarte ikke")
        return None
    if felt is None:
        melding = "Dokumentet ser skannet ut og må leses med KI"
        _utsett(grunnlag, filnavn, melding, "dokumentet kunne ikke leses")
        return None
    grunnlag.dokumenter[filnavn] = felt
    grunnlag.metode[filnavn] = metode
    return felt


def _utsett(
    grunnlag: Beslutningsgrunnlag, filnavn: str, melding: str, aarsak: str
) -> None:
    """Flagger en fil som ikke ble lest, og lar den vente på avklaring."""
    grunnlag.flagg.append(Flagg(filnavn, melding))
    grunnlag.venter[filnavn] = [aarsak]


def _logg_azurefeil(feil: Exception) -> None:
    melding = str(feil)
    if nokkel := os.getenv("CU_KEY"):
        melding = melding.replace(nokkel, "<CU_KEY>")
    logger.error("KI-tjenesten feilet: %s: %s", type(feil).__name__, melding)


def _vurder_fil(
    grunnlag: Beslutningsgrunnlag,
    filnavn: str,
    felt: dict[str, Felt],
    fodselsdato: date,
) -> None:
    """Legger til perioden, flaggene og eventuelle årsaker for ett dokument."""
    periode, periodeflagg = lag_periode(filnavn, felt, fodselsdato)
    if periode:
        grunnlag.perioder.append(periode)
    if aarsaker := finn_ventearsaker(periodeflagg):
        grunnlag.venter[filnavn] = aarsaker
    if Flagg(filnavn, FOR_18_AAR) in periodeflagg:
        grunnlag.telles_ikke[filnavn] = ["hele perioden er før fylte 18 år"]
    grunnlag.flagg += periodeflagg + sjekk_navn(filnavn, felt, grunnlag.person)


def _vurder_samlet(grunnlag: Beslutningsgrunnlag) -> None:
    """Flagger overlapp, holder motstrid utenfor og regner ut månedene."""
    perioder = grunnlag.perioder
    grunnlag.flagg += finn_overlapp(perioder)
    motstrid = finn_motstrid(perioder)
    for periode in motstrid:
        grunnlag.venter.setdefault(periode.fil, []).append("motstrid")
    grunnlag.maaneder = regn_maaneder([p for p in perioder if p not in motstrid])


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
    felt = les_med_vanlig_kode(filnavn, innhold)
    mangler_noe = felt is None or any(f.verdi is None for f in felt.values())
    if bruk_ki and mangler_noe:
        return hent_felt_foundry(filnavn, innhold, er_testattest), "KI"
    return felt, "Vanlig kode"
