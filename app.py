"""Streamlit-siden saksbehandleren ser."""

from datetime import date
from pathlib import Path

import streamlit as st

from ansiennitet.lesing import les_innhold, tegn_forste_side
from ansiennitet.models import FELTNAVN, Beslutningsgrunnlag, Felt, Flagg, Periode
from ansiennitet.pipeline import BILDEFORMATER, behandle, les_fodselsdatoer

ATTESTER = Path(__file__).parent / "data" / "testattester"
TESTFILER = "Bruk testattestene til personen"
EGNE_FILER = "Last opp egne filer"
GODKJENN = "Godkjenn forslaget"
BE_OM_MER = "Be om mer dokumentasjon"
AVVIS = "Avvis forslaget"


def velg_filer(person: str) -> list[tuple[str, object]]:
    """Lar saksbehandleren velge testattester eller laste opp egne PDF-er."""
    if st.radio("Velg dokumenter", [TESTFILER, EGNE_FILER]) == TESTFILER:
        fornavn = person.split()[0].lower()
        stier = sorted(ATTESTER.glob(f"{fornavn}_*"))
        return [(sti.name, sti) for sti in stier if sti.suffix in (".pdf", ".jpg")]
    opplastet = st.file_uploader(
        "Last opp PDF-er eller bilder",
        type=["pdf", "jpg", "png"],
        accept_multiple_files=True,
    )
    return [(fil.name, fil) for fil in opplastet]


def vis_dato(dato: date | None) -> str:
    return f"{dato:%d.%m.%Y}" if dato else "Ikke avklart"


def vis_prosent(prosent: float | None) -> str:
    if prosent is None:
        return "Ikke avklart"
    return f"{prosent:g} %".replace(".", ",")


def vis_forslag(filnavn: list[str], grunnlag: Beslutningsgrunnlag) -> None:
    st.subheader("Forslag til ansiennitet")
    aar, rest = divmod(grunnlag.maaneder, 12)
    forslag = f"{aar} år og {rest} {'måned' if rest == 1 else 'måneder'}"
    medregnet = {p.fil for p in grunnlag.perioder if p.slutt}
    utelatt = [navn for navn in filnavn if navn not in medregnet]
    if utelatt:
        st.markdown(f"**Foreløpig forslag: {forslag}**")
        st.markdown(f"Ikke medregnet: {', '.join(utelatt)} (se flagg)")
    else:
        st.markdown(f"**{forslag}**")


def vis_perioder(perioder: list[Periode]) -> None:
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


def vis_felt(felt: dict[str, Felt]) -> None:
    rader = [
        {
            "Felt": navn.capitalize(),
            "Verdi": felt[navn].verdi or "Ikke funnet",
            "Sikkerhet": f"{felt[navn].sikkerhet * 100:.0f} %",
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
    filer: list[tuple[str, object]], grunnlag: Beslutningsgrunnlag
) -> None:
    st.subheader("Dokumenter")
    for nummer, (navn, kilde) in enumerate(filer):
        lest_med = grunnlag.metode.get(navn, "Ikke lest")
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
                if navn in grunnlag.dokumenter:
                    vis_felt(grunnlag.dokumenter[navn])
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
    beslutning = st.radio(
        "Velg beslutning",
        [GODKJENN, BE_OM_MER, AVVIS],
        index=None,
        key=f"beslutning {nokkel}",
    )
    oppfylt = sjekk_krav(beslutning, nokkel)
    if st.button("Lagre beslutning", disabled=not oppfylt, key=f"lagre {nokkel}"):
        st.success(f"✅ Beslutning for {grunnlag.person}: {beslutning}")


def main() -> None:
    st.set_page_config(page_title="Lønnsansiennitet")
    st.title("Lønnsansiennitet")
    st.write("Demo med fiktive data. Systemet foreslår, saksbehandleren bestemmer.")

    fodselsdatoer = les_fodselsdatoer()
    person = st.selectbox("Velg person", list(fodselsdatoer))
    fodselsdato = fodselsdatoer[person]
    st.write(f"Fødselsdato: {vis_dato(fodselsdato)} (fra HR-systemet)")

    filer = velg_filer(person)
    bruk_ki = st.toggle("Bruk KI (Foundry)", value=True)
    if not filer:
        st.info("Last opp minst én fil for å få et forslag.")
        return
    grunnlag = behandle(person, fodselsdato, filer, bruk_ki)
    filnavn = [navn for navn, _ in filer]

    vis_forslag(filnavn, grunnlag)
    vis_perioder(grunnlag.perioder)
    vis_flagg(grunnlag.flagg)
    vis_dokumenter(filer, grunnlag)
    # Opplastede filer har en unik id, så en ny fil med samme navn må vurderes på nytt.
    filid = [getattr(kilde, "file_id", navn) for navn, kilde in filer]
    vis_beslutning(grunnlag, f"{person} {filid} {bruk_ki}")


main()
