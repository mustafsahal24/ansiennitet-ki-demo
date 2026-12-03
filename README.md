# Ansiennitetsportalen

KI-støtte for å beregne lønnsansiennitet ut fra attester.

Et demo-prosjekt. Alle attester og personer er fiktive.

## Problemet

Saksbehandlere bruker mye tid på å beregne lønnsansiennitet, fordi attestene er ulike: PDF med tekst, skannede dokumenter og bilder fra mobil. Oppsettet varierer, og noen attester er mangelfulle eller motsier hverandre.

**Målgruppe:** saksbehandlere som beregner lønnsansiennitet, og ansatte som sender inn attester.

**Antakelse som bør testes:** at løsningen sparer tid uten å gi flere feil. Det er ikke målt med ekte saksbehandlere.

## Hva løsningen gjør

- Den ansatte laster opp attester og oppgir arbeidsgiver, startdato og sluttdato.
- Koden leser PDF-er med tekst i et kjent oppsett.
- KI tolker resten: andre oppsett, engelsk, skannede dokumenter og bilder.
- Koden kontrollerer feltene, sammenligner med det den ansatte oppga, og regner.
- Saksbehandleren avklarer det som er usikkert, og tar beslutningen.
- Den ansatte ser resultatet.

**Eksempel: Kari, med de fem testattestene**

| Steg | Resultat |
|---|---|
| Med KI | 6 år og 5 måneder, foreløpig |
| Hvorfor foreløpig | To attester fra samme arbeidsgiver overlapper med ulik startdato. Den ene mangler sluttdato |
| Ikke medregnet | Sommerjobben, fordi hele perioden er før fylte 18 år |
| Avklaring | `kari_02` medregnes og `kari_05` medregnes ikke, begge med begrunnelse |
| Etter avklaring | 8 år og 3 måneder |
| Uten KI | 3 år, foreløpig. Fire av fem attester venter |

En usikker dato må også avklares før den telles. Ingen av testattestene har det.

## Slik henger det sammen

![Arkitektur: den ansatte laster opp, koden leser, KI tolker bare ved behov, koden kontrollerer og regner, og saksbehandleren bestemmer](docs/arkitektur.png)

| Steg | Hva som skjer |
|---|---|
| Opplasting | PDF, JPG eller PNG, med den ansattes egne opplysninger |
| Lesing | `pypdf` henter tekst. Faste ledetekster gir navn, arbeidsgiver, datoer og stillingsprosent |
| Tolkning | Bare ved behov: hele dokumentet sendes til Azure, som svarer med verdi og sikkerhet per felt |
| Regler | 18-årsgrensen, overlapp telles én gang, hele måneder, motstrid og avvik |
| Beslutning | Saksbehandleren godkjenner, regner selv, ber om mer dokumentasjon eller avviser |

KI leser og foreslår, koden kontrollerer og regner, mennesket bestemmer.

### Tekniske valg

| Valg | Hvorfor | Alternativ jeg valgte bort |
|---|---|---|
| Python og dataclasses | Lite kode som er lett å lese | Pydantic |
| Streamlit | Rask vei til en side å vise | Egen frontend og API |
| Kode først, KI bare ved behov | Billigere, og færre dokumenter sendes ut | KI på alt |
| Azure Content Understanding i Microsoft Foundry | Fast skjema med fem felt og sikkerhet per felt. Modellen er `gpt-4.1` | Fri tekst fra en språkmodell |
| Regler i kode | Samme svar hver gang, og kan testes | La modellen regne |
| Terskel på 80 % | Under den flagges feltet. Usikre datoer må avklares | Ingen terskel |
| Mellomlagrede KI-svar | Demoen virker uten nett, og samme fil sendes ikke på nytt | Kall hver gang |
| Avklaring per dokument | Saksbehandleren ser hva som er avgjort og hvorfor | Bare overstyre totalen |
| Ingen markering i dokumentet | Koordinatene fra KI var for upresise | Ramme rundt hver verdi |

### Hva jeg lærte

Usikre datoer ble først flagget, men likevel talt med. Det er rettet: dokumentet venter nå til et menneske har tatt stilling til datoen.

Koordinatene fra KI dekket ofte hele tekstblokker, ikke bare verdien. Derfor markerer løsningen ikke hvor i dokumentet svaret står.

## Avgrensninger

Dette gjenstår før ekte bruk:

- **Ingen database.** Innsendinger og beslutninger ligger bare i nettleserøkten.
- **Ingen tilgangskontroll.** Brukeren velger selv rolle i en nedtrekksliste.
- **Ingen logg** over hvem som gjorde hva, og ingen sletting.
- **Reglene er forenklet.** Bare de viktigste reglene fra tariffavtalen er med, og de er ikke kvalitetssikret av saksbehandlere. Deltid teller fullt ut til regelen er avklart.
- **Azure er eneste KI.** Kommunens egne GPU-er er ikke prøvd.
- **Terskelen er ikke kalibrert.**
- **Motstrid mot uleste dokumenter oppdages ikke.** De får ukjent arbeidsgiver.
- **Like filnavn** blandes sammen når saksbehandleren laster opp egne filer.
- **Bare første side** av et dokument vises.
- **`app.py` er stor** (over 600 linjer) og har ingen egne tester.

## Kvalitet

### Tester

```
python -m pytest
```

Testene kaller ikke Azure. Det er 91 tester:

| Fil | Antall | Sjekker blant annet |
|---|---|---|
| `tests/test_regler.py` | 43 | Datoer, 18-årsgrensen, overlapp, motstrid, avvik og telling |
| `tests/test_pipeline.py` | 36 | Måneder per testperson, usikre datoer og avklaringer |
| `tests/test_maling.py` | 12 | Sammenligningen med fasiten |

### Måling

Målt på 15 **fiktive** testattester ([MALING.md](MALING.md)):

| Metode | Riktige felt | Oppdiktede | Usikre | Feil uten flagg |
|---|---|---|---|---|
| Bare kode | 35 av 71 | 0 | 0 | 0 |
| KI | 71 av 71 | 0 | 3 | 0 |

Testattestene er laget til prosjektet og er ryddigere enn ekte attester. Tallene sier ikke hvor godt løsningen virker i praksis. Siden KI ikke hadde noen feil, viser målingen heller ikke om terskelen fanger feil.

### Universell utforming

Ingen WCAG-gjennomgang er gjort. Varsler har både symbol og tekst, og dokumentbildene har alternativ tekst. Det er ikke testet med skjermleser.

## Personvern og sikkerhet

- All data er fiktiv. Bruk aldri ekte attester i demoen.
- Skjemaet henter ut fem felt. **Hele dokumentet** sendes likevel til Azure, og svaret inneholder teksten i dokumentet.
- Azure-ressursen ligger i Sweden Central, og koden ber om at dataene behandles innenfor den samme geografien (`processing_location="geography"`).
- Svar for testattestene lagres i `data/foundry_svar/`. Svar for opplastede filer holdes i minnet til appen stoppes.
- Nøkkelen ligger i `.env`, som ikke er i Git.
- I demoen ser den ansatte bare sine egne innsendinger. Det er ikke en sikring.

Før ekte bruk må dette på plass: personvernvurdering (DPIA), databehandleravtale, ekte innlogging, tilgangsstyring og logging.

## Demo

Bruk samme nettleserfane hele veien.

1. Velg **Kari Nordmann** i menyen.
2. Last opp de fem `kari_`-filene fra `data/testattester/`. Fyll inn opplysningene fra `data/egenerklaeringer_test.json`, men skriv datoene som `DD.MM.ÅÅÅÅ`. La sluttdato stå tom for `kari_05`. Trykk **Send inn**.
3. Velg **Saksbehandler**, sak **Kari Nordmann** og **Innsendt av den ansatte**.
4. Slå **Bruk KI** av: 3 år. Slå den på: 6 år og 5 måneder.
5. Under **Avklaring**: velg **Medregn** for `kari_02` og **Ikke medregn** for `kari_05`. Skriv en begrunnelse for hver. Forslaget blir 8 år og 3 måneder.
6. Velg **Godkjenn forslaget**, kryss av, og trykk **Lagre beslutning**.
7. Velg **Kari Nordmann** igjen og se resultatet.

Valget **Testattester** gir samme tall uten opplasting, men beslutningen vises da ikke for den ansatte.

## Kjøre lokalt

Testet med Python 3.11 på Windows. Versjonene i `requirements.txt` er ikke låst.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

### Med Azure

Kopier `.env.example` til `.env` og fyll inn:

```
CU_ENDPOINT=<ditt-endepunkt>
CU_KEY=<din-nøkkel>
CU_ANALYZER_ID=<din-analysator>
```

Analysatoren må finnes i din Azure-ressurs. Definisjonen ligger i `analyzer.json`. Koden oppretter den ikke. Nye kall kan koste penger.

### Uten Azure

- Testattestene har lagrede svar og virker med KI på, også når de lastes opp.
- Saksbehandleren kan slå **Bruk KI** av.
- Andre filer som trenger KI, gir en feilmelding på siden. Ansattsiden har ingen bryter.

## Struktur

```
app.py                 Streamlit-sidene for den ansatte og saksbehandleren
ansiennitet/
  models.py            datatyper
  lesing.py            leser filer og tekst, og tegner første PDF-side
  uthenting.py         finner feltene med faste ledetekster eller Azure
  regler.py            kontrollerer, flagger og regner
  pipeline.py          kobler stegene sammen og bruker avklaringer
tests/                 pytest
data/testattester/     fiktive attester
data/foundry_svar/     lagrede KI-svar for testattestene
data/*.json            fasit, fiktive fødselsdatoer og egenerklæringer
lag_testattester.py    lager attestene og datafilene (bruker arial.ttf fra Windows)
mal_treffsikkerhet.py  måler mot fasiten og skriver MALING.md (kaller Azure hvis svar mangler)
analyzer.json          definisjonen av analysatoren
docs/arkitektur.png    arkitekturdiagrammet
.streamlit/            tema og skjult utviklermeny
.env.example           navnene på miljøvariablene
requirements.txt       pakker
CLAUDE.md              arbeidsregler for KI-assistenten
MALING.md              siste måling
```

## Bygge videre

### Ny regel fra tariffavtalen

1. Legg regelen i `ansiennitet/regler.py`: i `lag_periode` for ett dokument, eller i `regn_maaneder` for tellingen. `_juster_for_alder` er et eksempel.
2. Skal regelen stoppe tellingen til noen har avklart den, legg meldingen i `HINDRER_TELLING`.
3. Test i `tests/test_regler.py`. Hjelperen `lag(...)` kjører en gyldig attest med dine endringer. `avklar` i `pipeline.py` bruker de samme reglene.

### Nytt felt fra attesten

| Sted | Endring |
|---|---|
| `models.py` | Legg navnet i `FELTNAVN` |
| `uthenting.py` | Ledetekst i `LEDETEKSTER`, og ny verditype i `_verdi_som_tekst` ved behov |
| Azure og `analyzer.json` | Legg feltet i skjemaet |
| `regler.py` | `_kan_tolkes` og `_sjekk_felt`. Sjekk ordlyden i `finn_mangler` |
| `app.py` | `vis_oppgitt` må ha en nøkkel for hvert felt. `vis_status` leser ordlyden fra `finn_mangler` |
| `lag_testattester.py` | Verdien i attestene og fasiten |

Lagrede svar mangler det nye feltet. De må slettes og hentes på nytt.

### Bytte KI-tjeneste

Erstatt `hent_felt_foundry` i `uthenting.py`, for eksempel med en modell på kommunens egne GPU-er. Den nye funksjonen må følge dette:

```python
hent_felt(filnavn: str, innhold: bytes, lagre_paa_disk: bool) -> dict[str, Felt]
```

- Alle navn i `FELTNAVN` skal være med.
- Datoer skrives `DD.MM.ÅÅÅÅ`, tall som tekst.
- `sikkerhet` er mellom 0 og 1. Mangler verdien: `Felt(None, 0.0)`.
- Nettverks- og tjenestefeil må fanges: oppdater `AZURE_FEIL` i `pipeline.py`.
- `finn_modeller` i `mal_treffsikkerhet.py` leser formatet i Azure-svarene.

### Endre terskelen

Endre `TERSKEL` i `regler.py`. Den brukes av flaggene, avklaringen, tabellen i appen og målingen. Kjør testene og målingen etterpå. Laveste sikkerhet for en dato i testsettet er 84 %, så en høyere terskel gjør noen forslag foreløpige.

## Neste steg

1. Personvernvurdering, ROS-analyse og pilot med saksbehandlere, målt mot dagens arbeidsmåte.
2. Database med logg, og innlogging med Microsoft Entra ID.
3. Kobling til lønn og arkiv.
4. Velge Azure eller egne GPU-er ut fra piloten.
5. Flere regler: omsorgsarbeid, hjemmearbeid og permisjon.
6. Dele opp `app.py`, og sette opp CI/CD med GitHub Actions.
7. Raskere behandling av enkle saker.
