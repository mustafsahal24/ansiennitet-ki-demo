"""Validerer, regner og flagger. Leser ingen filer."""

import re
from datetime import date, datetime, timedelta
from itertools import combinations

from ansiennitet.models import FELTNAVN, Egenerklaering, Felt, Flagg, Periode

# Felt med lavere sikkerhet enn dette flagges.
# Deltid teller foreløpig fullt ut, fordi regelen må avklares med kommunen.
TERSKEL = 0.8

DATOFELT = ("startdato", "sluttdato")
UKJENT = "ukjent"
FOR_18_AAR = "Perioden er før fylte 18 år og telles ikke"
# Meldinger fra lag_periode som gjør at filen ikke telles før noe er avklart.
HINDRER_TELLING = {
    "Startdato mangler",
    "Startdato er ugyldig",
    "Startdato er etter dagens dato",
    "Sluttdato mangler",
    "Sluttdato er ugyldig",
    "Sluttdato er frem i tid",
    "Sluttdato er før startdato",
    # En usikker dato endrer ansienniteten hvis den er feil, så et menneske må
    # ta stilling til den. Usikkert navn og stillingsprosent endrer den ikke.
    "Startdato er usikker",
    "Sluttdato er usikker",
}


def tolk_dato(tekst: str | None) -> date | None:
    """Gjør DD.MM.ÅÅÅÅ om til dato. None hvis den mangler eller er ugyldig."""
    if tekst is None:
        return None
    try:
        return datetime.strptime(tekst, "%d.%m.%Y").date()
    except ValueError:
        return None


def lag_periode(
    fil: str, felt: dict[str, Felt], fodselsdato: date
) -> tuple[Periode | None, list[Flagg]]:
    """Lager en periode av feltene, og flagger det saksbehandleren må se på."""
    start = tolk_dato(felt["startdato"].verdi)
    slutt = tolk_dato(felt["sluttdato"].verdi)
    meldinger = _sjekk_felt(felt)
    if slutt and slutt > date.today():
        meldinger.append("Sluttdato er frem i tid")
        slutt = None
    datofeil = _finn_datofeil(start, slutt)
    meldinger += datofeil
    periode = None
    if start and not datofeil:
        periode = Periode(
            fil=fil,
            arbeidsgiver=felt["arbeidsgiver"].verdi or UKJENT,
            start=start,
            slutt=slutt,
            stillingsprosent=tolk_prosent(felt["stillingsprosent"].verdi),
        )
        periode, aldersmeldinger = _juster_for_alder(periode, fodselsdato)
        meldinger += aldersmeldinger
    return periode, [Flagg(fil, melding) for melding in meldinger]


def finn_datoer_til_avklaring(felt: dict[str, Felt]) -> dict[str, date | None]:
    """Datofeltene saksbehandleren må ta stilling til, med forslag fra attesten.

    Forslaget er datoen som ble funnet når den er usikker, ellers None.
    """
    datoer = {navn: tolk_dato(felt[navn].verdi) for navn in DATOFELT}
    start, slutt = datoer.values()
    # Står datoene i feil rekkefølge, vet vi ikke hvilken av dem som er feil.
    feil_rekkefolge = bool(start and slutt and slutt < start)
    til_avklaring = {}
    for navn, dato in datoer.items():
        usikker = felt[navn].sikkerhet < TERSKEL
        if dato is None or dato > date.today() or feil_rekkefolge or usikker:
            til_avklaring[navn] = dato if usikker else None
    return til_avklaring


def sjekk_navn(fil: str, felt: dict[str, Felt], person: str) -> list[Flagg]:
    """Flagger hvis dokumentet har et annet navn enn personen."""
    navn = felt["navn"].verdi
    if navn is None or navn.lower() == person.lower():
        return []
    return [Flagg(fil, f"Navnet i dokumentet ({navn}) er ikke likt {person}")]


def sammenlign_egenerklaering(
    fil: str, felt: dict[str, Felt], oppgitt: Egenerklaering
) -> list[Flagg]:
    """Flagger avvik mellom datoene den ansatte oppga og attesten. Dag teller ikke."""
    start = _maaned(tolk_dato(felt["startdato"].verdi))
    slutt = _maaned(tolk_dato(felt["sluttdato"].verdi))
    oppgitt_start, oppgitt_slutt = _maaned(oppgitt.start), _maaned(oppgitt.slutt)
    meldinger = []
    # Mangler startdatoen i attesten, er det allerede flagget.
    if start and start != oppgitt_start:
        meldinger.append(
            f"Den ansatte oppga startdato {oppgitt_start}, attesten sier {start}"
        )
    if oppgitt_slutt != slutt:
        meldinger.append(_beskriv_sluttavvik(oppgitt_slutt, slutt))
    return [Flagg(fil, melding) for melding in meldinger]


def finn_mangler(felt: dict[str, Felt], oppgitt: Egenerklaering) -> list[str]:
    """Det den ansatte får vite mangler eller ikke kunne leses i attesten."""
    meldinger = []
    for navn in FELTNAVN:
        verdi = felt[navn].verdi
        # Uten sluttdato fra den ansatte pågår jobben, så den trenger ikke å stå.
        if verdi is None and not (navn == "sluttdato" and oppgitt.slutt is None):
            ingen = "ikke noe" if navn == "navn" else "ingen"
            meldinger.append(f"Vi fant {ingen} {navn} i denne attesten")
        elif verdi is not None and not _kan_tolkes(navn, verdi):
            meldinger.append(f"Vi klarte ikke å lese {navn} i denne attesten")
    return meldinger


def finn_overlapp(perioder: list[Periode]) -> list[Flagg]:
    """Flagger par som overlapper i tid, og sier fra om de også er i motstrid."""
    flagg = []
    for a, b in combinations(perioder, 2):
        filer = f"{a.fil}, {b.fil}"
        if _overlapper(a, b):
            flagg.append(Flagg(filer, "Periodene overlapper i tid"))
        if _er_motstrid(a, b):
            flagg.append(Flagg(filer, "Samme arbeidsgiver, men ulik startdato"))
    return flagg


def samme_arbeidsgiver(a: str, b: str) -> bool:
    """Like navn, eller det ene inneholder det andre. Store og små teller ikke."""
    a, b = a.lower(), b.lower()
    return a in b or b in a


def finn_motstrid(perioder: list[Periode]) -> list[Periode]:
    """Periodene som ikke kan telles før motstriden er avklart."""
    return [p for p in perioder if any(_er_motstrid(p, annen) for annen in perioder)]


def finn_ventearsaker(flagg: list[Flagg]) -> list[str]:
    """Årsakene i flaggene fra lag_periode til at filen venter på avklaring."""
    return [
        f.melding[0].lower() + f.melding[1:]
        for f in flagg
        if f.melding in HINDRER_TELLING
    ]


def regn_maaneder(perioder: list[Periode]) -> int:
    """Teller hele måneder i avsluttede perioder.

    Perioder som overlapper eller ligger rett etter hverandre slås sammen,
    så overlappende tid telles én gang.
    """
    sammenslaatt: list[tuple[date, date]] = []
    for start, slutt in sorted((p.start, p.slutt) for p in perioder if p.slutt):
        if sammenslaatt and start <= sammenslaatt[-1][1] + timedelta(days=1):
            forrige_start, forrige_slutt = sammenslaatt[-1]
            sammenslaatt[-1] = (forrige_start, max(forrige_slutt, slutt))
        else:
            sammenslaatt.append((start, slutt))
    return sum(
        _hele_maaneder(start, slutt + timedelta(days=1))
        for start, slutt in sammenslaatt
    )


def _sjekk_felt(felt: dict[str, Felt]) -> list[str]:
    meldinger = []
    for navn in FELTNAVN:
        verdi = felt[navn].verdi
        visningsnavn = navn.capitalize()
        if verdi is None:
            meldinger.append(f"{visningsnavn} mangler")
            continue
        if felt[navn].sikkerhet < TERSKEL:
            meldinger.append(f"{visningsnavn} er usikker")
        if not _kan_tolkes(navn, verdi):
            if navn in DATOFELT:
                meldinger.append(f"{visningsnavn} er ugyldig")
            else:
                meldinger.append("Kunne ikke lese stillingsprosent")
    return meldinger


def _kan_tolkes(navn: str, verdi: str) -> bool:
    if navn in DATOFELT:
        return tolk_dato(verdi) is not None
    if navn == "stillingsprosent":
        return tolk_prosent(verdi) is not None
    return True


def _maaned(dato: date | None) -> str | None:
    return f"{dato:%m.%Y}" if dato else None


def _beskriv_sluttavvik(oppgitt: str | None, funnet: str | None) -> str:
    if oppgitt is None:
        return f"Den ansatte oppga ingen sluttdato, attesten sier {funnet}"
    if funnet is None:
        return f"Den ansatte oppga sluttdato {oppgitt}, men attesten har ingen"
    return f"Den ansatte oppga sluttdato {oppgitt}, attesten sier {funnet}"


def _finn_datofeil(start: date | None, slutt: date | None) -> list[str]:
    """Feil som gjør at det ikke kan lages en periode."""
    meldinger = []
    if start and start > date.today():
        meldinger.append("Startdato er etter dagens dato")
    if start and slutt and slutt < start:
        meldinger.append("Sluttdato er før startdato")
    return meldinger


def _juster_for_alder(
    periode: Periode, fodselsdato: date
) -> tuple[Periode | None, list[str]]:
    """Tid før 18-årsdagen teller ikke."""
    attenaarsdag = _attenaarsdag(fodselsdato)
    if periode.start >= attenaarsdag:
        return periode, []
    if periode.slutt and periode.slutt < attenaarsdag:
        return None, [FOR_18_AAR]
    periode.start = attenaarsdag
    return periode, [f"Startdato flyttet til 18-årsdagen {attenaarsdag:%d.%m.%Y}"]


def _attenaarsdag(fodselsdato: date) -> date:
    # 29. februar finnes aldri 18 år senere.
    if (fodselsdato.month, fodselsdato.day) == (2, 29):
        return date(fodselsdato.year + 18, 3, 1)
    return fodselsdato.replace(year=fodselsdato.year + 18)


def tolk_prosent(tekst: str | None) -> float | None:
    treff = re.search(r"\d+(?:[.,]\d+)?", tekst or "")
    return float(treff[0].replace(",", ".")) if treff else None


def _overlapper(a: Periode, b: Periode) -> bool:
    i_dag = date.today()
    return a.start <= (b.slutt or i_dag) and b.start <= (a.slutt or i_dag)


def _er_motstrid(a: Periode, b: Periode) -> bool:
    """Samme arbeidsgiver oppgir ulik startdato for perioder som overlapper."""
    return (
        UKJENT not in (a.arbeidsgiver, b.arbeidsgiver)
        and samme_arbeidsgiver(a.arbeidsgiver, b.arbeidsgiver)
        and a.start != b.start
        and _overlapper(a, b)
    )


def _hele_maaneder(fra: date, til: date) -> int:
    return (til.year - fra.year) * 12 + til.month - fra.month - (til.day < fra.day)
