"""Kobler stegene sammen."""

import json
import logging
import os
from dataclasses import replace
from datetime import date
from io import BytesIO
from pathlib import Path

from azure.core.exceptions import (
    HttpResponseError,
    ServiceRequestError,
    ServiceResponseError,
)

from ansiennitet.lesing import har_tekst, les_innhold, les_tekst
from ansiennitet.models import (
    FELTNAVN,
    Avklaring,
    Beslutningsgrunnlag,
    Egenerklaering,
    Felt,
    Flagg,
    Periode,
)
from ansiennitet.regler import (
    FOR_18_AAR,
    finn_datoer_til_avklaring,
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
    grunnlag = Beslutningsgrunnlag(
        person, perioder=[], flagg=[], maaneder=0, fodselsdato=fodselsdato
    )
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


def felt_for(grunnlag: Beslutningsgrunnlag, filnavn: str) -> dict[str, Felt]:
    """Feltene fra dokumentet. Tomme felt hvis det ikke ble lest."""
    tomme = {navn: Felt(None, 0.0) for navn in FELTNAVN}
    return grunnlag.dokumenter.get(filnavn, tomme)


def finn_avklaringsfeil(
    grunnlag: Beslutningsgrunnlag, filnavn: str, avklaring: Avklaring
) -> list[str]:
    """Det som hindrer at avklaringen kan brukes."""
    feil = [] if avklaring.begrunnelse.strip() else ["begrunnelse mangler"]
    if avklaring.medregn:
        _, flagg = _lag_avklart_periode(grunnlag, filnavn, avklaring)
        feil += finn_ventearsaker(flagg)
    return feil


def avklar(
    grunnlag: Beslutningsgrunnlag, avklaringer: dict[str, Avklaring]
) -> Beslutningsgrunnlag:
    """Et nytt grunnlag med avklaringene tatt med. Det opprinnelige endres ikke."""
    nytt = replace(
        grunnlag,
        perioder=list(grunnlag.perioder),
        venter=dict(grunnlag.venter),
        telles_ikke=dict(grunnlag.telles_ikke),
    )
    for filnavn, avklaring in avklaringer.items():
        if feil := finn_avklaringsfeil(grunnlag, filnavn, avklaring):
            raise ValueError(f"{filnavn}: {', '.join(feil)}")
        nytt.venter.pop(filnavn, None)
        nytt.telles_ikke.pop(filnavn, None)
        if avklaring.medregn:
            _sett_inn_periode(nytt, filnavn, avklaring)
        else:
            nytt.telles_ikke[filnavn] = [avklaring.begrunnelse]
    _regn_paa_nytt(nytt, avklaringer)
    return nytt


def _lag_avklart_periode(
    grunnlag: Beslutningsgrunnlag, filnavn: str, avklaring: Avklaring
) -> tuple[Periode | None, list[Flagg]]:
    """Samme regler som for attesten, med datoene saksbehandleren har fylt inn."""
    felt = dict(felt_for(grunnlag, filnavn))
    oppgitt = {"startdato": avklaring.startdato, "sluttdato": avklaring.sluttdato}
    for navn in finn_datoer_til_avklaring(felt):
        if oppgitt[navn]:
            felt[navn] = Felt(f"{oppgitt[navn]:%d.%m.%Y}", 1.0)
    return lag_periode(filnavn, felt, grunnlag.fodselsdato)


def _sett_inn_periode(
    grunnlag: Beslutningsgrunnlag, filnavn: str, avklaring: Avklaring
) -> None:
    periode, flagg = _lag_avklart_periode(grunnlag, filnavn, avklaring)
    # Perioden beholder plassen sin, så tabellen og flaggene står i samme rekkefølge.
    filer = [p.fil for p in grunnlag.perioder]
    plass = filer.index(filnavn) if filnavn in filer else len(filer)
    grunnlag.perioder = [p for p in grunnlag.perioder if p.fil != filnavn]
    if periode:
        grunnlag.perioder.insert(plass, periode)
    elif Flagg(filnavn, FOR_18_AAR) in flagg:
        grunnlag.telles_ikke[filnavn] = ["hele perioden er før fylte 18 år"]


def _regn_paa_nytt(
    grunnlag: Beslutningsgrunnlag, avklaringer: dict[str, Avklaring]
) -> None:
    """Flagger ny overlapp, lar ny motstrid vente og teller månedene."""
    aktive = [p for p in grunnlag.perioder if p.fil not in grunnlag.telles_ikke]
    nye_flagg = [f for f in finn_overlapp(aktive) if f not in grunnlag.flagg]
    grunnlag.flagg = grunnlag.flagg + nye_flagg
    for periode in finn_motstrid(aktive):
        aarsaker = grunnlag.venter.get(periode.fil, [])
        if periode.fil not in avklaringer and "motstrid" not in aarsaker:
            grunnlag.venter[periode.fil] = [*aarsaker, "motstrid"]
    grunnlag.maaneder = regn_maaneder(
        [p for p in aktive if p.fil not in grunnlag.venter]
    )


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
    # Venter dokumentet, kan det ikke avvises på grunn av alder ennå.
    if Flagg(filnavn, FOR_18_AAR) in periodeflagg and not aarsaker:
        grunnlag.telles_ikke[filnavn] = ["hele perioden er før fylte 18 år"]
    grunnlag.flagg += periodeflagg + sjekk_navn(filnavn, felt, grunnlag.person)


def _vurder_samlet(grunnlag: Beslutningsgrunnlag) -> None:
    """Flagger overlapp, lar motstrid vente og teller dem som ikke venter."""
    perioder = grunnlag.perioder
    grunnlag.flagg += finn_overlapp(perioder)
    for periode in finn_motstrid(perioder):
        grunnlag.venter.setdefault(periode.fil, []).append("motstrid")
    grunnlag.maaneder = regn_maaneder(
        [p for p in perioder if p.fil not in grunnlag.venter]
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
    felt = les_med_vanlig_kode(filnavn, innhold)
    mangler_noe = felt is None or any(f.verdi is None for f in felt.values())
    if bruk_ki and mangler_noe:
        return hent_felt_foundry(filnavn, innhold, er_testattest), "KI"
    return felt, "Vanlig kode"
