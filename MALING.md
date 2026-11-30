# Måling av treffsikkerhet

- Dato: 30.11.2026
- Modell: gpt-4.1
- Terskel for sikkerhet: 0.8
- Dokumenter: 15 testattester

| Gruppe | Metode | Riktige av mulige | Påfunn | Usikre | Feil uten flagg |
|---|---|---|---|---|---|
| Totalt | Vanlig kode | 35 av 71 | 0 | 0 | 0 |
| Totalt | KI | 71 av 71 | 0 | 3 | 0 |
| Standardoppsett | Vanlig kode | 29 av 29 | 0 | 0 | 0 |
| Standardoppsett | KI | 29 av 29 | 0 | 2 | 0 |
| Avvikende oppsett | Vanlig kode | 6 av 18 | 0 | 0 | 0 |
| Avvikende oppsett | KI | 18 av 18 | 0 | 1 | 0 |
| Engelsk | Vanlig kode | 0 av 5 | 0 | 0 | 0 |
| Engelsk | KI | 5 av 5 | 0 | 0 | 0 |
| Skannet eller bilde | Vanlig kode | 0 av 19 | 0 | 0 | 0 |
| Skannet eller bilde | KI | 19 av 19 | 0 | 0 | 0 |

## Hva tallene betyr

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

## Grupper

- **Standardoppsett:** kari_01.pdf, ola_07.pdf, ola_08.pdf, sara_11.pdf, sara_12.pdf, sara_15.pdf
- **Avvikende oppsett:** kari_02.pdf, kari_05.pdf, ola_06.pdf, ola_10.pdf
- **Engelsk:** sara_13.pdf
- **Skannet eller bilde:** kari_03.pdf, kari_04.jpg, ola_09.pdf, sara_14.pdf
