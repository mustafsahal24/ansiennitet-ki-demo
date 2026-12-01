"""Streamlit-sidene for den ansatte og saksbehandleren."""

import math
from datetime import date
from io import BytesIO

import streamlit as st

from ansiennitet.lesing import les_innhold, tegn_forste_side
from ansiennitet.models import (
    FELTNAVN,
    Beslutningsgrunnlag,
    Egenerklaering,
    Felt,
    Flagg,
    InnsendtFil,
    Periode,
)
from ansiennitet.pipeline import (
    BILDEFORMATER,
    behandle,
    finn_testattester,
    les_fodselsdatoer,
    les_testerklaeringer,
)
from ansiennitet.regler import TERSKEL, finn_mangler, tolk_dato

SAKSBEHANDLER = "Saksbehandler"
TESTFILER = "Bruk testattestene til personen"
INNSENDT = "Innsendt av den ansatte"
EGNE_FILER = "Last opp egne filer"
FILTYPER = ["pdf", "jpg", "png"]
GODKJENN = "Godkjenn forslaget"
BE_OM_MER = "Be om mer dokumentasjon"
AVVIS = "Avvis forslaget"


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


def vis_kvittering(
    person: str, fodselsdato: date, innsending: list[InnsendtFil]
) -> None:
    """Viser bare det som mangler, aldri avvik mellom egenerklæring og attest."""
    st.subheader("Kvittering for siste innsending")
    st.success("✅ Innsendingen er mottatt.")
    filer = [(f.navn, BytesIO(f.innhold)) for f in innsending]
    grunnlag = behandle(person, fodselsdato, filer)
    for fil in innsending:
        st.markdown(f"**{fil.navn}**")
        if fil.navn not in grunnlag.dokumenter:
            st.markdown(
                "- ⚠️ Vi klarte ikke å lese dette dokumentet. "
                "Saksbehandleren må lese det manuelt."
            )
            continue
        mangler = finn_mangler(grunnlag.dokumenter[fil.navn], fil.egenerklaering)
        if mangler:
            st.markdown("\n".join(f"- ⚠️ {melding}" for melding in mangler))
        else:
            st.markdown("Vi fant alt vi trengte i denne attesten.")


def vis_ansattside(person: str, fodselsdato: date) -> None:
    st.header(f"Innsending for {person}")
    opplastet = st.file_uploader(
        "Last opp attester (PDF eller bilde)",
        type=FILTYPER,
        accept_multiple_files=True,
        key=f"opplasting {person}",
    )
    skjemaer = [skjema_for_fil(fil) for fil in opplastet]
    like_navn = len({fil.name for fil in opplastet}) < len(opplastet)
    if like_navn:
        st.markdown("⚠️ To filer har samme navn. Fjern eller gi nytt navn til én.")
    klar = bool(skjemaer) and all(skjemaer) and not like_navn
    if opplastet and not klar:
        st.caption("Fyll ut arbeidsgiver og startdato for hver fil.")
    innsendinger = st.session_state.setdefault("innsendinger", {})
    if st.button("Send inn", disabled=not klar):
        innsendinger[person] = skjemaer
    if person in innsendinger:
        vis_kvittering(person, fodselsdato, innsendinger[person])


def velg_filer(
    person: str,
) -> tuple[list[tuple[str, object]], dict[str, Egenerklaering]]:
    """Dokumentene saksbehandleren velger, og egenerklæringene som hører til."""
    valg = st.radio("Velg dokumenter", [TESTFILER, INNSENDT, EGNE_FILER])
    if valg == TESTFILER:
        return finn_testattester(person), les_testerklaeringer()
    if valg == INNSENDT:
        innsending = st.session_state.get("innsendinger", {}).get(person, [])
        filer = [(f.navn, BytesIO(f.innhold)) for f in innsending]
        return filer, {f.navn: f.egenerklaering for f in innsending}
    opplastet = st.file_uploader(
        "Last opp PDF-er eller bilder", type=FILTYPER, accept_multiple_files=True
    )
    return [(fil.name, fil) for fil in opplastet], {}


def vis_dato(dato: date | None) -> str:
    return f"{dato:%d.%m.%Y}" if dato else "Ikke avklart"


def vis_prosent(prosent: float | None) -> str:
    if prosent is None:
        return "Ikke avklart"
    return f"{prosent:g} %".replace(".", ",")


def vis_aarsaker(tittel: str, filer: dict[str, list[str]]) -> None:
    if filer:
        linjer = [f"- {fil} ({', '.join(filer[fil])})" for fil in sorted(filer)]
        st.markdown("\n".join([f"{tittel}:", "", *linjer]))


def vis_forslag(grunnlag: Beslutningsgrunnlag) -> None:
    st.subheader("Forslag til ansiennitet")
    aar, rest = divmod(grunnlag.maaneder, 12)
    forslag = f"{aar} år og {rest} {'måned' if rest == 1 else 'måneder'}"
    etikett = "Foreløpig ansiennitet" if grunnlag.venter else "Ansiennitet"
    st.metric(etikett, forslag)
    if grunnlag.venter:
        st.warning(
            "Foreløpig forslag. Ett eller flere dokumenter venter på avklaring.",
            icon="⚠️",
        )
    vis_aarsaker("Venter på avklaring", grunnlag.venter)
    vis_aarsaker("Ikke medregnet", grunnlag.telles_ikke)


def vis_perioder(perioder: list[Periode], venter: dict[str, list[str]]) -> None:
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
            "Medregnet": "Nei, venter på avklaring" if p.fil in venter else "Ja",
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


def vis_egenerklaering(
    oppgitt: Egenerklaering, felt: dict[str, Felt] | None
) -> None:
    """Det den ansatte oppga, ved siden av det som ble funnet i attesten."""
    oppgitte = {
        "arbeidsgiver": oppgitt.arbeidsgiver,
        "startdato": vis_dato(oppgitt.start),
        "sluttdato": vis_dato(oppgitt.slutt) if oppgitt.slutt else "Ikke oppgitt",
    }
    rader = [
        {
            "Opplysning": navn.capitalize(),
            "Oppgitt av den ansatte": verdi,
            "Funnet i attesten": (felt[navn].verdi or "Ikke funnet")
            if felt
            else "Ikke lest",
        }
        for navn, verdi in oppgitte.items()
    ]
    st.table(rader, hide_index=True)


def vis_sikkerhet(felt: Felt) -> str:
    # Rundes ned, så 79,7 ikke vises som 80. round fjerner flyttallsstøy (57,999...).
    prosent = f"{math.floor(round(felt.sikkerhet * 100, 6))} %"
    # Samme vilkår som flaggene: et felt uten verdi mangler, det er ikke usikkert.
    if felt.verdi is not None and felt.sikkerhet < TERSKEL:
        return f"{prosent} ⚠️ Usikker"
    return prosent


def vis_felt(felt: dict[str, Felt]) -> None:
    rader = [
        {
            "Felt": navn.capitalize(),
            "Verdi": felt[navn].verdi or "Ikke funnet",
            "Sikkerhet": vis_sikkerhet(felt[navn]),
            "Funnet her i dokumentet": felt[navn].kilde or "Ikke funnet",
        }
        for navn in FELTNAVN
    ]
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
        st.caption(f"Viser side 1 av {antall_sider}")


def vis_dokumenter(
    filer: list[tuple[str, object]],
    grunnlag: Beslutningsgrunnlag,
    egenerklaeringer: dict[str, Egenerklaering],
) -> None:
    st.subheader("Dokumenter")
    for nummer, (navn, kilde) in enumerate(filer):
        lest_med = grunnlag.metode.get(navn, "Ikke lest")
        with st.expander(f"{navn} (Lest med: {lest_med})"):
            dokumentkolonne, feltkolonne = st.columns([3, 2])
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
                if navn in egenerklaeringer:
                    vis_egenerklaering(egenerklaeringer[navn], felt)
                if felt:
                    vis_felt(felt)
                else:
                    st.write("Ingen felt er hentet ut. Se flaggene.")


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
    return bool(begrunnelse.strip())


def vis_beslutning(grunnlag: Beslutningsgrunnlag, nokkel: str) -> None:
    """Lar saksbehandleren velge. En ny nokkel nullstiller valgene."""
    st.subheader("Beslutning")
    valg = [GODKJENN, BE_OM_MER, AVVIS]
    if grunnlag.venter:
        valg.remove(GODKJENN)
        st.markdown(
            "⚠️ Kan ikke godkjennes før alle dokumenter er avklart. "
            "Be om mer dokumentasjon, eller avvis med begrunnelse."
        )
    beslutning = st.radio(
        "Velg beslutning", valg, index=None, key=f"beslutning {nokkel}"
    )
    oppfylt = sjekk_krav(beslutning, nokkel)
    if st.button("Lagre beslutning", disabled=not oppfylt, key=f"lagre {nokkel}"):
        st.success(f"✅ Beslutning for {grunnlag.person}: {beslutning}")


def vis_saksbehandlerside(person: str, fodselsdato: date) -> None:
    st.write(f"Fødselsdato: {vis_dato(fodselsdato)} (fra HR-systemet)")
    filer, egenerklaeringer = velg_filer(person)
    bruk_ki = st.toggle("Bruk KI (Foundry)", value=True)
    if not filer:
        st.info(
            f"Ingen filer for {person}. "
            "Last opp en fil, eller vent på innsending fra den ansatte."
        )
        return
    grunnlag = behandle(person, fodselsdato, filer, bruk_ki, egenerklaeringer)

    st.divider()
    vis_forslag(grunnlag)
    st.divider()
    vis_perioder(grunnlag.perioder, grunnlag.venter)
    st.divider()
    vis_flagg(grunnlag.flagg)
    st.divider()
    vis_dokumenter(filer, grunnlag, egenerklaeringer)
    st.divider()
    # Opplastede filer har en unik id, så en ny fil med samme navn må vurderes på nytt.
    filid = [getattr(kilde, "file_id", navn) for navn, kilde in filer]
    vis_beslutning(grunnlag, f"{person} {filid} {bruk_ki}")


def velg_bruker(personer: list[str]) -> str:
    """Demoinnlogging i sidemenyen. Gir navnet på en ansatt, eller saksbehandler."""
    bruker = st.sidebar.selectbox(
        "Logget inn som (demo)",
        [*personer, SAKSBEHANDLER],
        format_func=lambda valg: valg
        if valg == SAKSBEHANDLER
        else f"{valg} (ansatt)",
    )
    st.sidebar.write(
        "I drift logger brukeren inn med kommunens innlogging. "
        "Ansatte ser bare sin egen sak."
    )
    return bruker


def main() -> None:
    tittel = "Beregning av lønnsansiennitet"
    st.set_page_config(page_title=tittel, layout="wide")
    st.title(tittel)
    st.write("Systemet foreslår, saksbehandleren bestemmer.")

    fodselsdatoer = les_fodselsdatoer()
    bruker = velg_bruker(list(fodselsdatoer))
    if bruker == SAKSBEHANDLER:
        sak = st.selectbox("Velg sak", list(fodselsdatoer))
        vis_saksbehandlerside(sak, fodselsdatoer[sak])
    else:
        vis_ansattside(bruker, fodselsdatoer[bruker])
    st.divider()
    st.caption("Demo med fiktive data. Ingen ekte personopplysninger.")


main()
