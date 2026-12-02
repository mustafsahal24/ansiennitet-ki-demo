"""Streamlit-sidene for den ansatte og saksbehandleren."""

import math
import re
from datetime import date
from io import BytesIO

import streamlit as st

from ansiennitet.lesing import les_innhold, tegn_forste_side
from ansiennitet.models import (
    FELTNAVN,
    Avklaring,
    Beslutningsgrunnlag,
    Egenerklaering,
    Felt,
    Flagg,
    InnsendtFil,
    Periode,
)
from ansiennitet.pipeline import (
    BILDEFORMATER,
    avklar,
    behandle,
    felt_for,
    finn_avklaringsfeil,
    finn_testattester,
    les_fodselsdatoer,
    les_testerklaeringer,
)
from ansiennitet.regler import (
    TERSKEL,
    finn_datoer_til_avklaring,
    finn_mangler,
    tolk_dato,
)

SAKSBEHANDLER = "Saksbehandler"
TESTFILER = "Testattester"
INNSENDT = "Innsendt av den ansatte"
EGNE_FILER = "Last opp filer"
FILTYPER = ["pdf", "jpg", "png"]
GODKJENN = "Godkjenn forslaget"
BE_OM_MER = "Be om mer dokumentasjon"
AVVIS = "Avvis forslaget"
EGEN_BEREGNING = "Godkjenn med egen beregning"
IKKE_AVKLART = "Ikke avklart"
MEDREGN = "Medregn"
IKKE_MEDREGN = "Ikke medregn"
# Det den ansatte ser i tabellen for dokumentene en beslutning gjelder.
STATUS_ETTER_BESLUTNING = {
    GODKJENN: "Behandlet",
    EGEN_BEREGNING: "Behandlet",
    BE_OM_MER: "Trenger mer dokumentasjon",
    AVVIS: "Avvist",
}


def finn_skjemafeil(start_tekst: str, slutt_tekst: str) -> list[str]:
    """Feil i datoene den ansatte har skrevet. Tomme felt er ikke feil her."""
    start, slutt = tolk_dato(start_tekst), tolk_dato(slutt_tekst)
    feil = []
    if start_tekst and not start:
        feil.append("Startdato må skrives som DD.MM.ÅÅÅÅ")
    if slutt_tekst and not slutt:
        feil.append("Sluttdato må skrives som DD.MM.ÅÅÅÅ")
    if start and slutt and slutt < start:
        feil.append("Sluttdato kan ikke være før startdato")
    return feil


def skjema_for_fil(fil: BytesIO) -> InnsendtFil | None:
    """Feltene den ansatte fyller ut for én fil. None til de er gyldige."""
    st.markdown(f"**{fil.name}**")
    arbeidsgiver = st.text_input(
        f"Arbeidsgiver for {fil.name}", key=f"arbeidsgiver {fil.file_id}"
    ).strip()
    start_tekst = st.text_input(
        f"Startdato for {fil.name} (DD.MM.ÅÅÅÅ)", key=f"start {fil.file_id}"
    ).strip()
    slutt_tekst = st.text_input(
        f"Sluttdato for {fil.name} (DD.MM.ÅÅÅÅ). "
        "La stå tom hvis jobben ikke er avsluttet.",
        key=f"slutt {fil.file_id}",
    ).strip()
    feil = finn_skjemafeil(start_tekst, slutt_tekst)
    for melding in feil:
        st.markdown(f"⚠️ {melding}")
    if feil or not arbeidsgiver or not start_tekst:
        return None
    oppgitt = Egenerklaering(
        arbeidsgiver, tolk_dato(start_tekst), tolk_dato(slutt_tekst)
    )
    return InnsendtFil(fil.name, les_innhold(fil), oppgitt)


def ramse_opp(ord: list[str]) -> str:
    """«a», «a og b» eller «a, b og c»."""
    return " og ".join(filter(None, [", ".join(ord[:-1]), ord[-1]]))


def vis_status(felt: dict[str, Felt] | None, oppgitt: Egenerklaering) -> str:
    """Kort status til den ansatte om det som mangler, aldri om avvik."""
    if felt is None:
        return "Til manuell behandling"
    mangler, uleste = [], []
    for melding in finn_mangler(felt, oppgitt):
        # Meldingene har formen «Vi ... <feltnavn> i denne attesten».
        navn = melding.removesuffix(" i denne attesten").split()[-1]
        (mangler if melding.startswith("Vi fant") else uleste).append(navn)
    deler = []
    if mangler:
        deler.append(f"mangler {ramse_opp(mangler)}")
    if uleste:
        deler.append(f"kunne ikke lese {ramse_opp(uleste)}")
    status = "; ".join(deler) or "til behandling"
    return status[0].upper() + status[1:]


def vis_vedtak(vedtak: dict) -> None:
    """Resultatet for den ansatte. Begrunnelsen for en godkjenning vises ikke."""
    if vedtak["valg"] in (GODKJENN, EGEN_BEREGNING):
        varighet = vis_varighet(vedtak["maaneder"])
        st.success(f"Saken er behandlet. Ansiennitet: {varighet}.", icon="✅")
    elif vedtak["valg"] == BE_OM_MER:
        melding = "Saksbehandleren ber om mer dokumentasjon:"
        st.warning(f"{melding}\n\n{vedtak['begrunnelse']}", icon="⚠️")
    else:
        st.error(f"Saken er avvist:\n\n{vedtak['begrunnelse']}", icon="❌")


def vis_innsendte(
    person: str, fodselsdato: date, innsendte: list[InnsendtFil]
) -> None:
    filer = [(f.navn, BytesIO(f.innhold)) for f in innsendte]
    grunnlag = behandle(person, fodselsdato, filer)
    vedtak = st.session_state.get("vedtak", {}).get(person)
    if vedtak:
        vis_vedtak(vedtak)
    st.subheader("Innsendte attester")
    rader = []
    for f in innsendte:
        # Samme objekt, ikke bare samme navn: en ny innsending er ikke behandlet.
        if vedtak and any(f is behandlet for behandlet in vedtak["filer"]):
            status = STATUS_ETTER_BESLUTNING[vedtak["valg"]]
        else:
            status = vis_status(grunnlag.dokumenter.get(f.navn), f.egenerklaering)
        rader.append(
            {
                "Dokument": f.navn,
                "Arbeidsgiver": f.egenerklaering.arbeidsgiver,
                "Periode": vis_periode(f.egenerklaering),
                "Status": status,
            }
        )
    st.table(rader, hide_index=True)


def send_inn(person: str, nye: list[InnsendtFil]) -> None:
    """Legger filene til i listen og tømmer opplastingsfeltet."""
    innsendinger = st.session_state.setdefault("innsendinger", {})
    alle = innsendinger.get(person, []) + nye
    # Samme filnavn beholder plassen sin, men får det nyeste innholdet.
    innsendinger[person] = list({f.navn: f for f in alle}.values())
    # En ny key gir et tomt opplastingsfelt.
    st.session_state["antall_innsendt"] = st.session_state.get("antall_innsendt", 0) + 1
    st.rerun()


def vis_ansattside(person: str, fodselsdato: date) -> None:
    st.header("Mine attester")
    st.write(
        "Last opp attestene dine og fyll inn arbeidsgiver, startdato og sluttdato "
        "for hver av dem. La sluttdato stå tom hvis du fortsatt jobber der."
    )
    opplastet = st.file_uploader(
        "Attester (PDF eller bilde)",
        type=FILTYPER,
        accept_multiple_files=True,
        key=f"opplasting {person} {st.session_state.get('antall_innsendt', 0)}",
    )
    skjemaer = [skjema_for_fil(fil) for fil in opplastet]
    like_navn = len({fil.name for fil in opplastet}) < len(opplastet)
    if like_navn:
        st.markdown("⚠️ To filer har samme navn. Fjern eller gi nytt navn til én.")
    klar = bool(skjemaer) and all(skjemaer) and not like_navn
    if st.button("Send inn", disabled=not klar):
        send_inn(person, skjemaer)
    if person in st.session_state.get("innsendinger", {}):
        vis_innsendte(person, fodselsdato, st.session_state["innsendinger"][person])
        st.success("✅ Innsendingen er mottatt.")


def velg_filer(
    person: str,
) -> tuple[str, list[tuple[str, object]], dict[str, Egenerklaering]]:
    """Dokumentvalget, filene og egenerklæringene som hører til."""
    valg = st.radio("Dokumenter", [TESTFILER, INNSENDT, EGNE_FILER])
    if valg == TESTFILER:
        return valg, finn_testattester(person), les_testerklaeringer()
    if valg == INNSENDT:
        innsending = st.session_state.get("innsendinger", {}).get(person, [])
        filer = [(f.navn, BytesIO(f.innhold)) for f in innsending]
        return valg, filer, {f.navn: f.egenerklaering for f in innsending}
    opplastet = st.file_uploader(
        "Last opp PDF-er eller bilder", type=FILTYPER, accept_multiple_files=True
    )
    return valg, [(fil.name, fil) for fil in opplastet], {}


def vis_dato(dato: date | None) -> str:
    return f"{dato:%d.%m.%Y}" if dato else "Ikke avklart"


def vis_prosent(prosent: float | None) -> str:
    if prosent is None:
        return "Ikke avklart"
    return f"{prosent:g} %".replace(".", ",")


def vis_periode(oppgitt: Egenerklaering) -> str:
    if oppgitt.slutt is None:
        return f"fra {vis_dato(oppgitt.start)}"
    return f"{vis_dato(oppgitt.start)}–{vis_dato(oppgitt.slutt)}"


def vis_funnet(navn: str, verdi: str | None) -> str:
    if verdi is None:
        return "Ikke funnet"
    # KI gir stillingsprosenten som et tall, vanlig kode med prosenttegn.
    if navn == "stillingsprosent" and re.fullmatch(r"\d+(?:[.,]\d+)?", verdi):
        return f"{verdi.replace('.', ',')} %"
    return verdi


def vis_aarsaker(
    boks, symbol: str, tittel: str, filer: dict[str, list[str]]
) -> None:
    """Viser én linje per dokument i en boks. Tomme lister gir ingen boks."""
    if filer:
        linjer = [f"{fil}: {', '.join(filer[fil])}" for fil in sorted(filer)]
        # To mellomrom før linjeskiftet gir ny linje i Markdown.
        boks("  \n".join([f"**{tittel}**", *linjer]), icon=symbol)


def vis_varighet(maaneder: int) -> str:
    aar, rest = divmod(maaneder, 12)
    return f"{aar} år og {rest} {'måned' if rest == 1 else 'måneder'}"


def vis_forslag(
    grunnlag: Beslutningsgrunnlag, avklaringer: dict[str, Avklaring]
) -> None:
    st.subheader("Forslag til ansiennitet")
    if grunnlag.venter:
        etikett = "Foreløpig ansiennitet"
    else:
        etikett = "Ansiennitet etter avklaring" if avklaringer else "Ansiennitet"
    st.metric(etikett, vis_varighet(grunnlag.maaneder))
    vis_aarsaker(st.warning, "⚠️", "Venter på avklaring", grunnlag.venter)
    valgt_bort = {fil for fil, a in avklaringer.items() if not a.medregn}
    ikke_medregnet = {
        f"{fil} (avklart)" if fil in valgt_bort else fil: aarsaker
        for fil, aarsaker in grunnlag.telles_ikke.items()
    }
    vis_aarsaker(st.info, "ℹ️", "Ikke medregnet", ikke_medregnet)


def vis_medregnet(
    fil: str, venter: dict[str, list[str]], avklaringer: dict[str, Avklaring]
) -> str:
    if fil in avklaringer:
        return "Ja, avklart" if avklaringer[fil].medregn else "Nei, avklart"
    return "Venter" if fil in venter else "Ja"


def vis_perioder(
    perioder: list[Periode],
    venter: dict[str, list[str]],
    avklaringer: dict[str, Avklaring],
) -> None:
    st.subheader("Perioder")
    if not perioder:
        st.write("Ingen perioder ble funnet.")
        return
    rader = [
        {
            "Fil": p.fil,
            "Arbeidsgiver": p.arbeidsgiver,
            "Start": vis_dato(p.start),
            "Slutt": vis_dato(p.slutt),
            "Stillingsprosent": vis_prosent(p.stillingsprosent),
            "Medregnet": vis_medregnet(p.fil, venter, avklaringer),
        }
        for p in perioder
    ]
    st.table(rader, hide_index=True)


def vis_flagg(flagg: list[Flagg]) -> None:
    st.subheader("Flagg")
    if not flagg:
        st.write("Ingen flagg.")
    per_fil: dict[str, list[str]] = {}
    for f in flagg:
        per_fil.setdefault(f.fil, []).append(f.melding)
    for fil, meldinger in per_fil.items():
        st.markdown(f"**{fil}**")
        st.markdown("\n".join(f"- ⚠️ {melding}" for melding in meldinger))


def vis_oppgitt(oppgitt: Egenerklaering) -> dict[str, str]:
    """Det den ansatte oppga, for hver av radene i tabellen."""
    slutt = vis_dato(oppgitt.slutt) if oppgitt.slutt else "Ikke oppgitt"
    return {
        "navn": "–",
        "arbeidsgiver": oppgitt.arbeidsgiver,
        "startdato": vis_dato(oppgitt.start),
        "sluttdato": slutt,
        "stillingsprosent": "–",
    }


def vis_metode(metode: str | None) -> str:
    return {"Vanlig kode": "Kode", None: "Ikke lest"}.get(metode, metode)


def vis_sikkerhet(felt: Felt) -> str:
    if felt.verdi is None:
        return "–"
    # Rundes ned, så 79,7 ikke vises som 80. round fjerner flyttallsstøy (57,999...).
    prosent = f"{math.floor(round(felt.sikkerhet * 100, 6))} %"
    return f"{prosent} ⚠️ Usikker" if felt.sikkerhet < TERSKEL else prosent


def vis_felt(
    felt: dict[str, Felt] | None,
    metode: str | None,
    oppgitt: Egenerklaering | None,
) -> None:
    """Én tabell per dokument. felt er None når dokumentet ikke ble lest."""
    rader = []
    for navn in FELTNAVN:
        rad = {"Opplysning": navn.capitalize()}
        if oppgitt:
            rad["Oppgitt av den ansatte"] = vis_oppgitt(oppgitt)[navn]
        rad["Funnet i attesten"] = (
            vis_funnet(navn, felt[navn].verdi) if felt else "Ikke lest"
        )
        # Bare KI gir en målt sikkerhet.
        if metode == "KI":
            rad["Sikkerhet"] = vis_sikkerhet(felt[navn])
        rader.append(rad)
    st.table(rader, hide_index=True)


def vis_dokument(navn: str, innhold: bytes) -> None:
    """Viser bildet, eller første side av PDF-en."""
    beskrivelse = f"Attest: {navn}, side 1"
    if navn.lower().endswith(BILDEFORMATER):
        st.image(innhold, width="stretch", alt=beskrivelse)
        return
    bilde, antall_sider = tegn_forste_side(innhold)
    st.image(bilde, width="stretch", alt=beskrivelse)
    if antall_sider > 1:
        st.write(f"Viser side 1 av {antall_sider}")


def vis_dokumenter(
    filer: list[tuple[str, object]],
    grunnlag: Beslutningsgrunnlag,
    egenerklaeringer: dict[str, Egenerklaering],
) -> None:
    st.subheader("Dokumenter")
    for nummer, (navn, kilde) in enumerate(filer):
        lest_med = vis_metode(grunnlag.metode.get(navn))
        with st.expander(f"{navn} (Lest med: {lest_med})"):
            dokumentkolonne, feltkolonne = st.columns(2)
            with dokumentkolonne:
                innhold = les_innhold(kilde)
                vis_dokument(navn, innhold)
                st.download_button(
                    "Last ned originalen",
                    innhold,
                    file_name=navn,
                    key=f"last ned {nummer}",
                    on_click="ignore",
                )
            with feltkolonne:
                felt = grunnlag.dokumenter.get(navn)
                oppgitt = egenerklaeringer.get(navn)
                if felt or oppgitt:
                    vis_felt(felt, grunnlag.metode.get(navn), oppgitt)
                if not felt:
                    st.write("Ingen felt er hentet ut. Se flaggene.")


def skjema_for_avklaring(
    grunnlag: Beslutningsgrunnlag, fil: str, nokkel: str
) -> Avklaring | None:
    """Valgene for ett dokument. None til avklaringen er gyldig."""
    valg = st.radio(
        "Avklaring",
        [IKKE_AVKLART, MEDREGN, IKKE_MEDREGN],
        key=f"avklaring {fil} {nokkel}",
        horizontal=True,
    )
    if valg == IKKE_AVKLART:
        return None
    datoer = {}
    if valg == MEDREGN:
        til_avklaring = finn_datoer_til_avklaring(felt_for(grunnlag, fil))
        for navn, forslag in til_avklaring.items():
            # Grensene utvides om forslaget er utenfor, ellers feiler datofeltet.
            tidligst, senest = date(1950, 1, 1), date(date.today().year + 10, 12, 31)
            datoer[navn] = st.date_input(
                navn.capitalize(),
                value=forslag,
                min_value=min(tidligst, forslag or tidligst),
                max_value=max(senest, forslag or senest),
                format="DD.MM.YYYY",
                key=f"{navn} {fil} {nokkel}",
            )
    begrunnelse = st.text_area(
        "Begrunnelse (må fylles ut)",
        height=68,  # Minste høyden Streamlit tillater, omtrent to linjer.
        key=f"hvorfor {fil} {nokkel}",
    ).strip()
    avklaring = Avklaring(
        medregn=valg == MEDREGN,
        startdato=datoer.get("startdato"),
        sluttdato=datoer.get("sluttdato"),
        begrunnelse=begrunnelse,
    )
    feil = finn_avklaringsfeil(grunnlag, fil, avklaring)
    for melding in feil:
        st.markdown(f"⚠️ {melding[0].upper()}{melding[1:]}")
    return None if feil else avklaring


def vis_dokumentflagg(flagg: list[Flagg], fil: str) -> None:
    """Flaggene for ett dokument. Gjelder flagget to, nevnes det andre."""
    linjer = []
    for f in flagg:
        if f.fil == fil:
            linjer.append(f"- ⚠️ {f.melding}")
        elif f.fil.startswith(f"{fil}, ") or f.fil.endswith(f", {fil}"):
            andre = f.fil.removeprefix(f"{fil}, ").removesuffix(f", {fil}")
            linjer.append(f"- ⚠️ {f.melding} (med {andre})")
    st.markdown("\n".join(linjer))


def vis_avklaringer(
    grunnlag: Beslutningsgrunnlag, nokkel: str
) -> dict[str, Avklaring]:
    """Ett kort for hvert dokument som venter. Gir de gyldige avklaringene."""
    avklaringer, flaggplasser = {}, {}
    if grunnlag.venter:
        st.subheader("Avklaring")
    # En avklaring kan gi ny motstrid, så listen hentes på nytt til alle er vist.
    while nye := sorted(
        (aarsaker := avklar(grunnlag, avklaringer).venter).keys() - flaggplasser.keys()
    ):
        for fil in nye:
            with st.container(border=True):
                st.markdown(f"**{fil} · {', '.join(aarsaker[fil])}**")
                flaggplasser[fil] = st.empty()
                if avklaring := skjema_for_avklaring(grunnlag, fil, nokkel):
                    avklaringer[fil] = avklaring
    # Flaggene fylles inn til slutt, så de er de samme som under «Flagg».
    flagg = avklar(grunnlag, avklaringer).flagg
    for fil, plass in flaggplasser.items():
        with plass.container():
            vis_dokumentflagg(flagg, fil)
    return avklaringer


def sjekk_krav(beslutning: str | None, nokkel: str) -> bool:
    """Viser det beslutningen krever, og sier om kravet er oppfylt."""
    if beslutning is None:
        return False
    if beslutning == GODKJENN:
        return st.checkbox(
            "Jeg har kontrollert dokumentene og flaggene", key=f"vurdert {nokkel}"
        )
    begrunnelse = st.text_area(
        "Begrunnelse (må fylles ut)", key=f"begrunnelse {nokkel}"
    )
    kontrollert = beslutning != EGEN_BEREGNING or st.checkbox(
        "Jeg har kontrollert dokumentene og beregnet ansienniteten selv.",
        key=f"egen vurdert {nokkel}",
    )
    return kontrollert and bool(begrunnelse.strip())


def velg_egen_beregning(forslag: int, nokkel: str) -> int:
    """År og måneder fra saksbehandleren, som antall måneder."""
    forslag_aar, forslag_rest = divmod(forslag, 12)
    aar = st.number_input("År", 0, 60, forslag_aar, key=f"aar {nokkel}")
    rest = st.number_input("Måneder", 0, 11, forslag_rest, key=f"maaneder {nokkel}")
    return aar * 12 + rest


def lag_godkjenningsmelding(egne: int, forslag: int, begrunnelse: str) -> str:
    melding = f"✅ Godkjent: {vis_varighet(egne)}, satt av saksbehandler."
    if egne != forslag:
        melding += f" Systemets forslag var {vis_varighet(forslag)}."
    return f"{melding}\n\nBegrunnelse: {begrunnelse}"


def lag_beslutningsmelding(
    grunnlag: Beslutningsgrunnlag,
    beslutning: str,
    avklaringer: dict[str, Avklaring],
) -> str:
    if beslutning != GODKJENN:
        return f"✅ Beslutning for {grunnlag.person}: {beslutning}"
    melding = f"✅ Godkjent: {vis_varighet(grunnlag.maaneder)}."
    if not avklaringer:
        return melding
    linjer = [
        f"- {fil} ({'medregnet' if a.medregn else 'ikke medregnet'}): {a.begrunnelse}"
        for fil, a in sorted(avklaringer.items())
    ]
    return "\n".join([melding, "", "Avklaringer:", "", *linjer])


def vis_beslutning(
    grunnlag: Beslutningsgrunnlag,
    avklaringer: dict[str, Avklaring],
    innsendte: list[InnsendtFil],
    nokkel: str,
) -> None:
    """Lar saksbehandleren velge. En ny nokkel nullstiller valgene.

    Beslutningen lagres for den ansatte bare når innsendte filer er behandlet.
    """
    st.subheader("Beslutning")
    valg = [GODKJENN, EGEN_BEREGNING, BE_OM_MER, AVVIS]
    if grunnlag.venter:
        valg.remove(GODKJENN)
        st.markdown(
            "⚠️ Forslaget er foreløpig. Avklar dokumentene over, "
            "eller godkjenn med egen beregning."
        )
    beslutning = st.radio(
        "Velg beslutning", valg, index=None, key=f"beslutning {nokkel}"
    )
    if beslutning == EGEN_BEREGNING:
        egne = velg_egen_beregning(grunnlag.maaneder, nokkel)
    oppfylt = sjekk_krav(beslutning, nokkel)
    if st.button("Lagre beslutning", disabled=not oppfylt, key=f"lagre {nokkel}"):
        begrunnelse = ""
        if beslutning != GODKJENN:
            begrunnelse = st.session_state[f"begrunnelse {nokkel}"].strip()
        if beslutning == EGEN_BEREGNING:
            maaneder = egne
            melding = lag_godkjenningsmelding(egne, grunnlag.maaneder, begrunnelse)
        else:
            maaneder = grunnlag.maaneder
            melding = lag_beslutningsmelding(grunnlag, beslutning, avklaringer)
        if innsendte:
            st.session_state.setdefault("vedtak", {})[grunnlag.person] = {
                "valg": beslutning,
                "maaneder": maaneder,
                "begrunnelse": begrunnelse,
                "filer": innsendte,
            }
        st.success(melding)


def vis_saksbehandlerside(person: str, fodselsdato: date) -> None:
    st.write(f"Fødselsdato: {vis_dato(fodselsdato)}")
    valg, filer, egenerklaeringer = velg_filer(person)
    bruk_ki = st.toggle("Bruk KI", value=True)
    if not filer:
        st.info(
            f"Ingen filer for {person}. "
            "Last opp en fil, eller vent på innsending fra den ansatte."
        )
        return
    grunnlag = behandle(person, fodselsdato, filer, bruk_ki, egenerklaeringer)

    # Opplastede filer har en unik id, så en ny fil med samme navn må vurderes på nytt.
    filid = [getattr(kilde, "file_id", navn) for navn, kilde in filer]
    nokkel = f"{person} {valg} {filid} {bruk_ki}"

    st.divider()
    # Fylles til slutt, fordi avklaringene lenger ned endrer forslaget.
    oversikt = st.container()
    st.divider()
    vis_dokumenter(filer, grunnlag, egenerklaeringer)
    st.divider()
    avklaringer = vis_avklaringer(grunnlag, nokkel)
    avklart = avklar(grunnlag, avklaringer)
    if avklaringer:
        st.write(
            f"Forslag etter avklaring: {vis_varighet(avklart.maaneder)} "
            f"(før: {vis_varighet(grunnlag.maaneder)})."
        )
    with oversikt:
        vis_forslag(avklart, avklaringer)
        st.divider()
        vis_perioder(avklart.perioder, avklart.venter, avklaringer)
        st.divider()
        vis_flagg(avklart.flagg)
    if grunnlag.venter:
        st.divider()
    # En endret avklaring gir et nytt forslag, så beslutningen nullstilles.
    innsendte = []
    if valg == INNSENDT:
        innsendte = st.session_state["innsendinger"][person]
    vis_beslutning(avklart, avklaringer, innsendte, f"{nokkel} {avklaringer}")


def velg_bruker(personer: list[str]) -> str:
    """Demoinnlogging i sidemenyen. Gir navnet på en ansatt, eller saksbehandler."""
    return st.sidebar.selectbox("Logget inn som", [*personer, SAKSBEHANDLER])


def main() -> None:
    tittel = "Ansiennitetsportalen"
    st.set_page_config(page_title=tittel, layout="wide")
    st.title(tittel)

    fodselsdatoer = les_fodselsdatoer()
    bruker = velg_bruker(list(fodselsdatoer))
    if bruker == SAKSBEHANDLER:
        sak = st.selectbox("Velg sak", list(fodselsdatoer))
        vis_saksbehandlerside(sak, fodselsdatoer[sak])
    else:
        vis_ansattside(bruker, fodselsdatoer[bruker])
    st.divider()
    st.markdown(":small[Demo med fiktive data. Ingen ekte personopplysninger.]")


main()
