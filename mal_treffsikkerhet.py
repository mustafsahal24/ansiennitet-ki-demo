"""Måler treffsikkerheten til vanlig kode og KI på testattestene."""

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

from ansiennitet.lesing import har_tekst, les_tekst
from ansiennitet.models import FELTNAVN, Felt
from ansiennitet.pipeline import BILDEFORMATER, DATAMAPPE, TESTATTESTMAPPE
from ansiennitet.regler import (
    DATOFELT,
    TERSKEL,
    samme_arbeidsgiver,
    tolk_dato,
    tolk_prosent,
)
from ansiennitet.uthenting import SVARMAPPE, hent_felt_foundry, hent_felt_regelbasert

RAPPORT = Path(__file__).parent / "MALING.md"
GRUPPER = {
    "Standardoppsett": [
        "kari_01.pdf",
        "ola_07.pdf",
        "ola_08.pdf",
        "sara_11.pdf",
        "sara_12.pdf",
        "sara_15.pdf",
    ],
    "Avvikende oppsett": ["kari_02.pdf", "kari_05.pdf", "ola_06.pdf", "ola_10.pdf"],
    "Engelsk": ["sara_13.pdf"],
    "Skannet eller bilde": ["kari_03.pdf", "kari_04.jpg", "ola_09.pdf", "sara_14.pdf"],
}
FORKLARING = """## Hva tallene betyr

- **Riktige av mulige:** felt med riktig verdi, av alle felt der fasiten har en verdi.
- **Påfunn:** metoden fant en verdi der fasiten sier at det ikke finnes noen.
- **Usikre:** verdier med sikkerhet under terskelen. Disse flagges.
- **Feil uten flagg:** feil verdi med sikkerhet på eller over terskelen, så
  saksbehandleren får ikke varsel om usikkerhet. Dette er det viktigste tallet.
  Påfunn med så høy sikkerhet telles også her.

Datoer og tall gjøres like før sammenligning. Navn og arbeidsgiver sammenlignes
uten å skille store og små bokstaver, og arbeidsgiver regnes som riktig hvis den
ene teksten inneholder den andre.

Vanlig kode gir alltid sikkerhet 1.0 når den finner en verdi. Tallene gjelder bare
de fiktive testattestene og sier ikke hvor godt metodene virker på ekte dokumenter.
"""


def er_riktig(navn: str, verdi: str, fasit: str | float) -> bool:
    """Sammenligner en uthentet verdi med fasiten for feltet."""
    if navn in DATOFELT:
        dato = tolk_dato(verdi)
        return dato is not None and dato.isoformat() == fasit
    if navn == "stillingsprosent":
        return tolk_prosent(verdi) == fasit
    if navn == "arbeidsgiver":
        return samme_arbeidsgiver(verdi, fasit)
    return verdi.lower() == fasit.lower()


def tell(felt: dict[str, Felt], fasit: dict) -> Counter:
    """Teller resultatet for ett dokument."""
    antall = Counter()
    for navn in FELTNAVN:
        verdi, riktig = felt[navn].verdi, fasit[navn]
        antall["mulige"] += riktig is not None
        if verdi is None:
            continue
        usikker = felt[navn].sikkerhet < TERSKEL
        feil = riktig is None or not er_riktig(navn, verdi, riktig)
        antall["riktige"] += not feil
        antall["påfunn"] += riktig is None
        antall["usikre"] += usikker
        antall["feil uten flagg"] += feil and not usikker
    return antall


def les_med_vanlig_kode(sti: Path) -> dict[str, Felt]:
    tekst = "" if sti.suffix in BILDEFORMATER else les_tekst(sti)
    if not har_tekst(tekst):
        return {navn: Felt(None, 0.0) for navn in FELTNAVN}
    return hent_felt_regelbasert(tekst)


def les_med_ki(sti: Path) -> dict[str, Felt]:
    return hent_felt_foundry(sti.name, sti.read_bytes(), lagre_paa_disk=True)


def lag_tabell(fasit: dict) -> str:
    metoder = {"Vanlig kode": les_med_vanlig_kode, "KI": les_med_ki}
    resultat = {
        metode: {fil: tell(les(TESTATTESTMAPPE / fil), fasit[fil]) for fil in fasit}
        for metode, les in metoder.items()
    }
    linjer = [
        "| Gruppe | Metode | Riktige av mulige | Påfunn | Usikre | Feil uten flagg |",
        "|---|---|---|---|---|---|",
    ]
    for gruppe, filer in ({"Totalt": list(fasit)} | GRUPPER).items():
        for metode, per_fil in resultat.items():
            sum_ = sum((per_fil[fil] for fil in filer), Counter())
            linjer.append(
                f"| {gruppe} | {metode} | {sum_['riktige']} av {sum_['mulige']} "
                f"| {sum_['påfunn']} | {sum_['usikre']} | {sum_['feil uten flagg']} |"
            )
    return "\n".join(linjer)


def finn_modeller() -> str:
    """Modellene som står oppført i de lagrede svarene."""
    modeller = set()
    for sti in SVARMAPPE.glob("*.json"):
        forbruk = json.loads(sti.read_text(encoding="utf-8"))["usage"]["tokens"]
        # Nøklene har formen "modell-input", "modell-cached-input" og "modell-output".
        modeller |= {re.sub(r"(-cached)?-(input|output)$", "", n) for n in forbruk}
    return ", ".join(sorted(modeller))


def lag_rapport() -> str:
    fasit = json.loads((DATAMAPPE / "fasit.json").read_text(encoding="utf-8"))
    grupper = "\n".join(
        f"- **{gruppe}:** {', '.join(filer)}" for gruppe, filer in GRUPPER.items()
    )
    # Tabellen lages først, så modellen også leses fra nye svar.
    tabell = lag_tabell(fasit)
    return (
        "# Måling av treffsikkerhet\n\n"
        f"- Dato: {date.today():%d.%m.%Y}\n"
        f"- Modell: {finn_modeller()}\n"
        f"- Terskel for sikkerhet: {TERSKEL}\n"
        f"- Dokumenter: {len(fasit)} testattester\n\n"
        f"{tabell}\n\n{FORKLARING}\n## Grupper\n\n{grupper}\n"
    )


def main() -> None:
    rapport = lag_rapport()
    print(rapport)
    RAPPORT.write_text(rapport, encoding="utf-8")


if __name__ == "__main__":
    main()
