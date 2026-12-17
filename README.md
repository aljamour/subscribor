# Subscribor

**Find alle dine abonnementer og faste betalinger direkte fra bankens CSV-eksport.**

De fleste danskere har flere abonnementer, end de tror: streaming, fitness, apps, forsikringer, aviser.
De trækkes automatisk, priserne stiger stille og roligt, og man glemmer at opsige dem.
Bankernes apps viser posteringer én ad gangen, men giver ikke et samlet overblik over *faste* betalinger.

Subscribor læser din kontoudskrift og finder selv:

- **Alle tilbagevendende betalinger**: ugentlige, hver 14. dag, månedlige, kvartalsvise, halvårlige og årlige
- **Hvad de koster pr. måned og pr. år** i alt
- **Prisstigninger**, fx "Netflix er steget 16 % og koster nu 149 kr."
- **Stoppede betalinger**, så du kan tjekke, at noget faktisk er opsagt
- **Hvad du sparer**, hvis du opsiger udvalgte abonnementer
- **Næste forventede betaling** for hvert abonnement
- **Advarsel før fornyelse**: årlige, halvårlige og kvartalsvise abonnementer, der fornyes inden for 30 dage,
  fx "Dropbox (årlig, 1.199 kr.) fornyes om ca. 20 dage. Opsig inden da, hvis du ikke bruger det."

Når du kører appen på din egen computer, forlader dine data den aldrig. Filen gemmes ikke på disk,
analysen slettes fra hukommelsen efter højst en time, og der sendes ingen brugsstatistik til Streamlit.

## Hvorfor ikke bare bruge en eksisterende løsning?

- **Bankernes apps** viser dine udgifter, men de lister posteringer og kategorier for én bank ad gangen.
  De samler ikke de faste betalinger og fortæller ikke, hvad hvert abonnement koster om året.
- **Betalingsservice** giver et overblik over dine BS-aftaler, men kun dem. Abonnementer, der trækkes
  på kortet (Netflix, Spotify, apps, fitness), er ikke med, og det er netop dem, man glemmer.
- **Budget-apps** kræver adgang til din netbank via en tredjepart. Den kendte danske budget-app Spiir
  lukkede i juni 2026, og alternativerne kræver typisk bankintegration eller en konto.

| | Subscribor | Bankens app | Betalingsservice | Budget-apps |
|---|---|---|---|---|
| Finder faste betalinger automatisk | ✅ | delvist | kun BS-aftaler | ✅ |
| Kortbetalinger (Netflix, Spotify ...) | ✅ | ✅ (som posteringer) | ❌ | ✅ |
| Viser pris pr. år og prisstigninger | ✅ | ❌ | ❌ | delvist |
| Advarer før dyre årlige fornyelser | ✅ | ❌ | ❌ | ❌ / delvist |
| Samler flere banker/konti | ✅ (upload flere filer) | ❌ | ✅ | ✅ |
| Kræver ingen login, konto eller bankadgang | ✅ | – | – | ❌ |

## Installation

Kræver [uv](https://docs.astral.sh/uv/getting-started/installation/). uv henter selv en passende Python (3.12 eller nyere).

```bash
git clone https://github.com/aljamour/subscribor.git
cd subscribor
uv sync
uv run streamlit run app.py
```

Appen åbner på http://localhost:8501. Slå "Brug eksempeldata" til for at prøve den uden egne data.

### Med Docker

```bash
docker build -t subscribor .
docker run -p 8501:8501 subscribor
```

## Sådan henter du din CSV-fil

Log ind i netbanken, find kontoen og vælg **Eksportér / Download posteringer → CSV**.
Vælg gerne de seneste 12-24 måneder, så årlige abonnementer også bliver fundet.

Appen genkender automatisk:

- skilletegn: `;` `,` og tabulator
- tegnsæt: UTF-8, Windows-1252 (som mange danske banker bruger) og UTF-16
- beløb: `-1.234,56`, `-1234.56`, `1,234.56`, `kr. -99,00`
- datoer: `31.12.2025`, `31-12-2025`, `31/12/2025`, `2025-12-31`, også med klokkeslæt
- kolonnenavne: fx `Dato`/`Bogført`/`Date`, `Tekst`/`Beskrivelse`/`Description`, `Beløb`/`Amount`

## Projektstruktur

```
subscribor/
├── app.py                  # Streamlit-brugerfladen
├── subscribor/
│   ├── parser.py           # læser bankernes CSV-formater
│   └── detector.py         # finder abonnementer
├── tests/                  # pytest
├── sample_data/            # opdigtet eksempel-kontoudtog
├── scripts/                # genererer eksempeldata
├── .streamlit/config.toml  # slår brugsstatistik fra og sætter upload-grænse
├── pyproject.toml          # afhængigheder og config til ruff, pyright og pytest
├── uv.lock                 # låste versioner
└── Dockerfile
```

## Sådan virker det

```
CSV-fil(er) ─▶ parser.py ─▶ [date, description, amount] ─▶ detector.py ─▶ abonnementer ─▶ app.py (UI)
```

1. **`subscribor/parser.py`** gætter filens format og laver en ensartet tabel.
   Ved flere filer fjernes posteringer, der optræder i begge (overlappende perioder).
2. **`subscribor/detector.py`**:
   - Renser teksten, så `Dankort-nota NETFLIX.COM 4521` og `VISA/DANKORT Netflix.com` bliver til samme nøgle (`netflix.com`).
   - Grupperer udgifter pr. nøgle og måler dagene mellem betalinger.
   - Hvis mindst 75 % af intervallerne passer til en frekvens (fx 30 ± 5 dage) og beløbene ligger inden for 40 % af medianen, er det et abonnement.
   - Har én butik flere abonnementer (fx to Apple-tjenester), deles gruppen op efter præcist beløb.
   - Et abonnement regnes som stoppet, hvis næste forventede betaling er udeblevet i over en halv periode.
   - `upcoming_renewals()` finder aktive abonnementer med interval på 91 dage eller mere, hvis næste
     betaling forventes inden for 30 dage. Månedlige udelades, fordi de fornyes hele tiden.
3. **`app.py`** er Streamlit-brugerfladen: nøgletal, advarsler om prisstigninger, tabel med "Opsig?"-afkrydsning,
   diagram, stoppede betalinger og de konkrete posteringer bag hvert abonnement.

## Udvikling: tests, lint og typer

```bash
uv run pytest                # tests
uv run ruff check .          # lint (regler E, F, I, UP, linjelængde 100)
uv run ruff format --check . # formatering
uv run pyright               # typetjek
```

Al konfiguration ligger i `pyproject.toml`. Dev-værktøjerne ligger i `[dependency-groups] dev`,
og præcise versioner er låst i `uv.lock`.

Testene dækker parsing af forskellige bankformater, fejlbeskeder, dublet-håndtering,
genkendelse af frekvenser, prisstigninger, stoppede abonnementer og at almindelige indkøb *ikke* bliver fundet.

Eksempeldata kan genskabes med `uv run python scripts/generate_sample_data.py` (data er opdigtet).

## Begrænsninger

- Mindst 3 betalinger kræves for månedlige abonnementer og 2 for årlige. Nye abonnementer dukker derfor først op efter et par måneder.
- Hvis en tjeneste skifter navn i posteringsteksten, ses den som to forskellige.
- Faste overførsler til personer (fx husleje via MobilePay) bliver også fundet. Det er bevidst, for det er også faste udgifter.
