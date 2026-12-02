# ansiennitet-ki-demo

## Bakgrunn

Demo til et jobbintervju i en kommune. Ansatte laster opp attester fra
tidligere jobber. Programmet henter ut navn, arbeidsgiver, startdato,
sluttdato og stillingsprosent, regner ut lønnsansiennitet og flagger det som
er usikkert. En saksbehandler godkjenner alltid. Kun fiktive data.

## Regler for hvordan vi jobber

- Minimal kode med maksimal effekt. Ikke lag filer, mapper eller pakker som
  ikke er bedt om.
- Gjør bare steget som er bedt om, og stopp. Ikke begynn på neste steg.
- Etter hvert forslag eller endring: oppsummer kort på norsk hva som ble
  gjort, hvilke filer som ble endret og hvorfor.
- Hvis noe er uklart, spør i stedet for å gjette.
- Aldri skriv nøkler eller hemmeligheter i koden, og aldri commit .env.
- Bruk dataclasses fra standardbiblioteket, ikke Pydantic.

## Kodekvalitet

- Ryddig, strukturert og lett å lese. Korte funksjoner med tydelige norske navn.
- Minst mulig kode som løser oppgaven. Ingen kode "i tilfelle vi trenger det senere".
- Ingen ubrukte importer, funksjoner eller variabler.
- Bruk funksjoner fremfor klasser når det holder.
- Ikke skjul feil med try/except.
- Kommentarer bare der koden ikke forklarer seg selv.
- Etter hver endring: les gjennom koden selv, fjern det som ikke trengs, og
  oppgi antall linjer i hver fil du endret.

## Struktur

```
ansiennitet-ki-demo/
  README.md
  .gitignore
  requirements.txt
  .streamlit/config.toml  # lyst tema, hovedfarge og skjult utviklermeny
  app.py                  # Streamlit-sidene for den ansatte og saksbehandleren
  lag_testattester.py     # lager falske attester
  mal_treffsikkerhet.py   # måler vanlig kode og KI mot fasiten
  MALING.md               # resultatet av siste måling
  data/testattester/
  ansiennitet/
    __init__.py
    models.py             # datatyper: Felt, Periode, Egenerklaering, InnsendtFil,
                          # Flagg, Avklaring, Beslutningsgrunnlag
    lesing.py             # henter tekst fra PDF
    uthenting.py          # finner feltene (vanlig kode eller Foundry)
    regler.py             # validerer, regner og flagger
    pipeline.py           # kobler stegene sammen
  tests/
    test_regler.py
    test_pipeline.py
    test_maling.py
```
