---
name: bsim-parametervariation
description: Parametervariation og følsomhedsanalyse med BSim (bsim-plugin) – mange varianter af én basismodel (Sobol, tilfældig eller fuldfaktoriel), kørt parallelt med BSimCLI, med resultattabel til Excel og Data Explorer og rangering af hvilke parametre der betyder mest. Brug når brugeren vil variere en eller flere parametre, lave en parameterstudie, følsomhedsanalyse, Monte Carlo, Sobol-sampling, "prøve mange kombinationer", eller nævner BSim Parameter Variation, BSim manager, OATBSim eller InputMatrix.
---

# Parametervariation med BSim

Dette erstatter Excel-arket `BSim_ParameterVariation.xlsm`, AutoIt-scriptet `OATBSim.exe` og
efterbehandlingsscriptet. Alt kører gennem fire værktøjer:

| Trin | Værktøj |
|---|---|
| 1. Byg varianterne | `create_variation(path, parameters, samples, sampling, seed)` |
| 2. Simulér (i baggrunden, parallelt) | `run_variation(dir, models, workers)` |
| 3. Følg med | `get_variation_status(dir)` |
| 4. Saml resultaterne | `variation_results(dir, metrics, time)` |
| 5. Udforsk interaktivt (PCP) | `variation_pcp(dir, metrics, time, color_by)` |

Detaljer og kilder står i `docs/parameter-variation.md`.

## Arbejdsgang

1. **Forstå modellen:** Brug `describe_model` eller `list_zones`. Find felterne med
   `xpath_query`, fx `/DIS2/INFILTRATION/basic_air_change` eller
   `/DIS2/WINDOOR[id='Vindue1']/has_glazing`. Kontrollér, at XPath'en rammer det, brugeren mener.
   **Alle** elementer, som XPath'en rammer, får samme værdi (som i Excel-arket).
2. **Oversæt ønsket til parametre.** Vis dem i en tabel med navn, XPath, fordeling og basisværdi,
   og få brugerens accept, før du bygger.

   | Brugeren siger | Parameter |
   |---|---|
   | "infiltration mellem 0,05 og 0,35" | `{"name": "Infiltration", "xpath": "DIS2/INFILTRATION/basic_air_change", "range": [0.05, 0.35], "decimals": 3}` |
   | "1 til 11 personer" | `{"name": "Personer", "xpath": "DIS2/PEOPLE_LOAD/number_of_people", "range": [1, 11], "step": 1}` |
   | "en af glastyperne 31.01.100–102" | `"values": ["31.01.100", "31.01.101", "31.01.102"]` |
   | "sætpunkt normalfordelt om 23 °C (21–25)" | `"normal": {"mean": 23, "std": 1, "min": 21, "max": 25}` |
   | "g-værdi og LT følger samme glas" | to parametre med `values` af samme længde og samme `"dim": 1` |
   | "personer ud fra arealet" | `{"name": "Personer", "expression": "ceil(Areal / 2)", ...}` med en `Areal`-parameter |
   | "samme værdi i alle" | `"value": 400` |

3. **Antal og sampling:**
   - `sobol` er standard. Den giver jævn dækning, og 20–50 modeller pr. parameter er et godt udgangspunkt
     for en følsomhedsanalyse.
   - `grid` giver alle kombinationer af diskrete niveauer. Sig antallet, før du bygger: 3 × 3 × 4 = 36.
   - `random` er Monte Carlo.
   - Notér `seed`. Med samme seed og `start_row` kan serien fortsættes: kør 1–20, og byg senere
     21–40 med `start_row=21`.
4. **Byg:** Kør `create_variation`. Vis `ranges` og et par rækker fra `preview`. Står der
   `warnings` (fx databasen ikke findes), så stop og løs det først.
5. **Test få først** (vejledningens råd): Kør `run_variation(dir, models="0-3")`, og tjek med
   `get_variation_status`, at de er OK. Kør derefter `run_variation(dir)` for resten. Modeller, der
   allerede er OK, springes over.
6. **Mens det kører:** `get_variation_status` viser antal pr. status og et estimat over resterende
   minutter. Spørg ikke hvert sekund. Én kørsel af en lille model tager få sekunder, en stor model
   minutter.
7. **Resultater:** Kør `variation_results(dir, metrics, time)`. Spørg om tidsfilter, hvis det er
   relevant:
   - `"all"` er alle timer.
   - `"inuse"` er man–fre kl. 8–16.
   - Eget filter: `{"weekdays": [1, 2, 3, 4, 5], "hours": [9, 17], "exclude": [["07-01", "08-15"]]}`.
     Time 9 er kl. 8–9.

## Præsentation

- **Tabel pr. nøgletal:** basis, min (model), median og maks (model).
- **Følsomhed:** Vis de vigtigste parametre med Spearman ρ. Over 0,7 i absolut værdi er stærk
  sammenhæng, 0,3–0,7 moderat og under 0,3 svag. Fortegnet angiver retningen, fx "mere infiltration →
  færre timer over 27 °C".
  - `kategorisk: true` betyder, at parameteren er tekst rangeret efter rækkefølgen i `values`.
    Sig, at ρ kun giver mening, hvis rækkefølgen betyder noget.
- **Filer:** Giv stierne til `<navn>.xlsx` (Excel, med fanen "Opsætning") og
  `<navn>_dataexplorer.txt`. Den sidste kan uploades i Data Explorer
  (https://buildingdesign.moe.dk/dataexplorer/) og vist som parallelkoordinatplot.
- **Grafer** (se `bsim-grafer`):
  - punktdiagram af den vigtigste parameter mod nøgletallet
  - søjler med ρ pr. parameter
- **Få modeller:** Med under ca. 10 modeller er ρ usikker. Sig det.

## PCP (parallelkoordinatplot) til udforskning

`variation_pcp` skriver én HTML-fil (`<variation>/pcp.html`). Den åbnes med dobbeltklik, virker
offline og kræver ingen server. Brug samme `metrics` og `time` som i `variation_results`, og vælg
`color_by` efter brugerens hovedspørgsmål, fx timer over 27 °C. Giv stien, og tilbyd
`open_in_browser=true`.

Fortæl kort, hvad siden kan:
- Træk lodret på en akse for at filtrere, eller skriv min/maks i filtertabellen.
- Histogrammerne og tabellerne over synlige løsninger og deres min/maks følger filteret.
- De synlige løsninger kan gemmes som CSV.
- **TOM-følsomhed:** Den viser inputtets andel (%) af den samlede følsomhed pr. nøgletal.
  - Dummy er et tilfældigt input. Et input på niveau med Dummy har ingen målbar effekt.
  - "Beregn for synlige løsninger" genberegner TOM på det filtrerede udsnit, fx "blandt løsningerne
    med under 25 timer over 27 °C: hvad betyder så mest?". Det kræver mindst 30 synlige løsninger.
- **Antal modeller:** TOM kræver mange modeller. Under ca. 30 er tallene støj, og værktøjet siger det
  i `note`. Ved 80 modeller på brugerens testmodel lå et input uden effekt på 10 % og Dummy på 14 %.

I svaret skal du nævne de 2–3 største input pr. nøgletal fra `tom` og sammenligne dem med Dummy.
Spearman ρ fra `variation_results` viser retningen (op eller ned). TOM viser styrken, også når
sammenhængen ikke er monoton.

## Faldgruber

- **Databasen** skal ligge ved den gemte sti eller ved siden af basismodellen. Varianterne bruger
  basismodellens database.
- **Fejlede modeller** (`failed` i status) får tomme rækker i Excel og udelades i Data
  Explorer-filen. Vis årsagen.
  - `HANG` betyder, at BSimCLI hang ved opstart tre gange. Prøv igen med færre `workers`.
  - `NAN_RESULTS` betyder, at BSimCLI skrev `-nan` i alle værdier, selvom kørslen sluttede med exit 0.
    Det sker tilfældigt i ca. 1–4 % af kørslerne, også ved én kørsel ad gangen. Modellen køres
    automatisk igen op til tre gange. `attempts` i status viser, hvor mange forsøg der blev brugt.
- **`workers`:** Ét pr. CPU-kerne er et fornuftigt maksimum. Standard er 4.
- **Resultatlisten:** Har modellen en tom liste, tilføjes standardlisten. Skal nøgletallene bruge
  andre variabler (fx `RelHumid`), så giv `variables` til `run_variation`.
- **Skift af konstruktion eller glas:** Det er en reference (`#n`). Værdien skal være en reference,
  der findes i modellen. Databasen skal indeholde materialerne (vejledningen, trin 1).
- **Geometri:** `VECTOR3D[y='6.36']/y` flytter alle punkter med den koordinat. Brug `[id='...']` for
  ét punkt (vejledningen s. 9).
- **Pladsforbrug:** `.g97` og `.s97` slettes efter OK kørsel (`keep_raw=true` beholder dem). Resten
  fylder ca. 1 MB pr. model.
