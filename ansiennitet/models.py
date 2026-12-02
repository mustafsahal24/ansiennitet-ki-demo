"""Datatyper for ansiennitet-ki-demo. Ingen logikk her."""

from dataclasses import dataclass, field
from datetime import date

FELTNAVN = ["navn", "arbeidsgiver", "startdato", "sluttdato", "stillingsprosent"]


@dataclass
class Felt:
    """Én opplysning hentet fra en attest, med usikkerhet og kilde."""

    verdi: str | None
    sikkerhet: float
    kilde: str = ""


@dataclass
class Periode:
    """Én arbeidsperiode fra en attest. Uavklarte perioder telles ikke."""

    fil: str
    arbeidsgiver: str
    start: date
    slutt: date | None
    stillingsprosent: float | None


@dataclass
class Egenerklaering:
    """Det den ansatte selv oppgir om et arbeidsforhold. Brukes bare til kontroll."""

    arbeidsgiver: str
    start: date
    slutt: date | None


@dataclass
class InnsendtFil:
    """Én fil den ansatte har sendt inn, med egenerklæringen."""

    navn: str
    innhold: bytes
    egenerklaering: Egenerklaering


@dataclass
class Flagg:
    """Noe saksbehandleren må se på og vurdere manuelt."""

    fil: str
    melding: str


@dataclass
class Avklaring:
    """Saksbehandlerens avgjørelse for et dokument som venter."""

    medregn: bool
    sluttdato: date | None
    begrunnelse: str
    startdato: date | None = None


@dataclass
class Beslutningsgrunnlag:
    """Det saksbehandleren får til slutt: perioder, flagg og forslag til ansiennitet."""

    person: str
    perioder: list[Periode]
    flagg: list[Flagg]
    maaneder: int
    # Trengs for 18-årsgrensen når en avklaring gir en ny periode.
    fodselsdato: date
    # Filnavn til feltene som ble funnet i dokumentet.
    dokumenter: dict[str, dict[str, Felt]] = field(default_factory=dict)
    # Filnavn til "Vanlig kode" eller "KI".
    metode: dict[str, str] = field(default_factory=dict)
    # Filnavn til årsakene til at filen ikke er medregnet.
    venter: dict[str, list[str]] = field(default_factory=dict)
    telles_ikke: dict[str, list[str]] = field(default_factory=dict)
