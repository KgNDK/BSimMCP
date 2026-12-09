---
name: bsim-resultater
description: Analysér og præsentér resultater fra en BSim-simulering (bsim-plugin) for brugeren – nøgletal, overtemperatur, energiforbrug, varmebalance og sammenligning af varianter i klare tabeller. Brug efter run_simulation, eller når brugeren spørger "hvordan gik det", "hvor varmt bliver det", "hvad er varmeforbruget", "sammenlign kørslerne", "vis resultaterne".
---

# Præsentation af BSim-resultater

Målet er, at brugeren forstår resultatet på 10 sekunder og kan stole på tallene. Vis aldrig rå
JSON og aldrig lange tidsserier i chatten.

## Arbejdsgang

1. **Hent nøgletal:** `summarize_results(run_dir)`. Kig på `period`, `objects` og `variables`.
   - Mangler den variabel, brugeren spørger om, så kør igen med
     `run_simulation(path, variables=[...])`. Se `list_result_variables` for navnene.
     Stavemåden skal være nøjagtig (`TzFloor`, ikke `Tzfloor`), og udeobjektet hedder `[Outdoor]`.
   - Står en variabel i `zero_all_period`, er den nul hele perioden. Nævn det kort, hvis det er
     relevant ("ingen køling i modellen"), og vis den ikke i tabellen.
2. **Forstå modellen:** `describe_model(path)` giver zonernes navne, areal, volumen og aktive
   systemer. Det skal bruges til nøgletal pr. m² og til at forklare resultaterne.
3. **Svar i den rækkefølge:** konklusion → tabel → forbehold → forslag til næste skridt.
   Tilbyd en graf (skill `bsim-grafer`), når tidsforløb eller fordeling betyder noget.

## Formatering

- Brug **dansk talformat**: decimalkomma og punktum som tusindtalsseparator, fx `1.234,5 kWh`.
- Afrund fornuftigt: temperaturer med 1 decimal, energi i hele kWh (eller MWh over 10.000 kWh),
  timer som hele tal, og effekt i kW med 2 decimaler.
- Skriv altid enheden i kolonneoverskriften, ikke i hver celle.
- Brug zonens id, som det står i modellen (fx `ThermalZone183`). Har modellen et mere sigende
  navn, så skriv det i parentes.
- Én tabel pr. emne. Zoner er rækker, og nøgletal er kolonner.
- Fremhæv det afgørende med fed, fx en zone, der overskrider et krav. Brug ikke emojis.

### Skabelon: indeklima

| Zone | Areal (m²) | Top min / middel / maks (°C) | Timer > 26 °C | Timer > 27 °C |
|---|---:|---|---:|---:|
| ThermalZone183 | 19,6 | 18,2 / 21,4 / 29,8 | **312** | 140 |

### Skabelon: energi

| Zone | Varme (kWh) | Varme (kWh/m²) | Sol ind (kWh) | Personer (kWh) | Belysning (kWh) |
|---|---:|---:|---:|---:|---:|

`sum_kWh` på en kW-variabel er energien over perioden. Hver række i resultatfilen er en time, og
summen er derfor i kWh. Er perioden ikke et helt år (se `period.hours`, et helt år er 8760), så
skriv perioden i overskriften.

## Faglige forbehold (skal med, når de er relevante)

- **Overtemperatur:** `hours_above` tæller **alle** timer i perioden, ikke kun brugstiden.
  Krav i fx BR18-vejledningen (ofte højst 100 t > 26 °C og 25 t > 27 °C for kontorer og skoler)
  gælder brugstiden. Tallet her er derfor konservativt og kan ikke sammenlignes direkte. Spørg,
  hvilket krav der gælder, før du skriver "overholder" eller "overholder ikke".
- **Top er øjebliksværdien ved timens slutning.** `TopMean` er timemiddel og skal bruges, hvis
  brugeren vil have middeltemperaturer pr. time.
- **Varmebalance:** qHeating, qSunRad, qPeople, qEquipment og qLighting er tilskud (positive).
  qTransmis, qInfilt, qVenting og qVentilat kan have begge fortegn. qCooling er negativ.
  `positive_kWh`/`negative_kWh` viser de to dele hver for sig.
- **Nabo-rum** (behave_like) er ikke en del af zonen. Deres resultater hører ikke til zonen.
- Nævn modelfejl, hvis tallene tyder på dem, fx en zone uden varme med en minimumstemperatur
  under 0 °C. Men konkludér ikke uden at kigge i modellen (`list_zones`, `get_element`).

## Sammenligning af varianter

Ved flere kørsler (fx før og efter en ændring med `set_value`):

1. Kør `summarize_results` for hver `run_dir`.
2. Lav én tabel med varianterne som kolonner og nøgletallene som rækker. Tilføj en kolonne med
   ændringen (Δ og %).
3. Skriv først, hvad der blev ændret (fil og værdi), og derefter effekten. Ændringer under ca.
   1 % eller 1 time skal kaldes "ingen mærkbar forskel".

## Data til brugeren selv

`export_results(run_dir, variables=[...])` skriver en ren CSV (UTF-8, decimalpunktum, ISO-tid) i
kørselsmappen til Excel eller egne scripts. Giv stien, ikke indholdet.

## Rapport

Tilbyd en Word-rapport, når brugeren skal dele eller aflevere resultatet:
`make_report(run_dir, room_types={...})`. Den indeholder modellen (periode, vejrfil, zoner,
konstruktioner, systemer og skemaer), tjekket af modellen, nøgletal pr. zone, en månedsgraf for
varme og køling, en varighedskurve og vurderingen mod branchevejledningen. Med
`variation_dir=...` kommer variationens spredning og følsomhed med. Uden `room_types` udelades
tjek og vurdering. Rapporten gemmes i kørselsmappen. Giv stien, og sig at den er lavet
automatisk og bør gennemlæses, før den sendes videre.
