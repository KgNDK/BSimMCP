# Plan: v0.3 – flere modelværktøjer, målsøgning og rapport

2026-12-09. Bygger videre på v0.2.0. Reglerne fra `PLAN.md` gælder stadig: kun dette repo,
aldrig overskrive en inputmodel, intet gæt på XML eller CLI (fund skrives i `docs/`), ét commit
pr. fase med pytest først, stop ved hvert CHECKPOINT og korte værktøjssvar.

## Rækkefølge og hvorfor

TIME_DEFINITION og DAY_PROFILE kan deles af flere systemer. Skal man ændre skemaet for ét system,
skal objektet ofte kopieres først. Derfor kommer generelle objektændringer før skemaer.
Målsøgning bruger både ændringer og simulering og kommer derfor efter. Konstruktioner kræver
mest research (databasen), så den del ligger efter første checkpoint.

| Fase | Indhold | Nye værktøjer (forslag) |
|---|---|---|
| 1 | Kopiér og fjern objekter | `copy_object`, `remove_object` |
| 2 | Skemaer: vis og ændr | `describe_schedules`, `set_schedule` |
| **CHECKPOINT A** | Mikkel tester fase 1–2 på en rigtig model | |
| 3 | Målsøgning: mindste/største værdi, der opfylder et krav | `find_value` (+ `pareto` på en variation) |
| 4 | Vejrfil og periode | `list_weather_files`, `set_weather`, `set_period` |
| **CHECKPOINT B** | Mikkel tester fase 3–4 | |
| 5 | Konstruktioner og materialer (database) | `list_constructions`, `construction_layers`, `replace_construction` |
| 6 | Rapport (Word) | `make_report` + skill-opdatering |
| 7 | Oprydning af kørsler og variationer | `list_runs`, `clean_runs` |
| **CHECKPOINT C** | Samlet test, derefter v0.3.0 | |

## Fase 1 – flere ændringer, kopiér og fjern objekter

- ~~`set_values`~~: udgår. `set_value(changes=[...])` gør det allerede i én ny fil.
- **`copy_object(path, id, changes={felt: værdi}, attach={objekt: felt})`**: lav en kopi af et
  objekt med nyt rid sidst i filen (samme layout som `add_params_list`), evt. med andre feltværdier, og
  hæng den på et referencefelt (fx en zones `has_service` eller et systems `has_schedule`).
  Kopien er overfladisk: referencer peger på de samme objekter. Geometri (CELL, FACE, …) kan ikke
  kopieres.
- **`remove_object(path, id)`**: fjern et objekt og fjern det fra de referencelister, der peger
  på det. Afvises, hvis et enkelt-referencefelt peger på det (det ville give en hængende
  reference) eller hvis det er geometri.
- **Skal verificeres (regel 3):** at BSimCLI accepterer et kopieret SYSTEM/SCHEDULE med nyt rid
  på en zone, og et fjernet SYSTEM, ved at simulere og se resultatet ændre sig som ventet.
  Fund skrives i `docs/xml-structure.md`.

## Fase 2 – skemaer

`schedules.py` kan allerede regne, hvornår et system kører. Nyt:

- **`describe_schedules(path, system=None)`**: for hvert system (eller ét): de ordnede
  SCHEDULE-linjer i klar tekst ("hverdage kl. 8–17, jan–dec: 100 %"), en ugeprofil (ugedag × time,
  effektiv %), driftstimer pr. år og hvilke andre systemer der deler samme TIME_DEFINITION eller
  DAY_PROFILE. Kort svar; ugeprofil kun for ét system.
- **`set_schedule(path, system, schedule_index, hours/days/months/weeks/profile)`**: ændr
  tidsdefinitionen eller profilen for ét system. Deles objektet med andre systemer, kopieres det
  først (fase 1), så kun det valgte system ændres. Svaret viser driftstimer før og efter.
- Ferie/lukkeperioder: via `weeks`/`months`. Om BSim har helligdage, undersøges i koden; der gættes
  ikke.

## Fase 3 – målsøgning

- **`find_value(path, xpath, low, high, metric, limit, direction)`**: halveringssøgning med
  simuleringer. Eksempel: "mindste luftskifte, så timer over 27 °C i brugstiden ≤ 100".
  Bruger `variation`-maskineriet (kørsel, tidsfilter, nøgletal) og `decimals`/`step` som stop.
  Tjekker først, at kravet er opfyldt i den ene ende og ikke i den anden; ellers stop med besked.
  Gemmer alle mellemresultater i en mappe og returnerer værdien, kurven og den endelige model.
- **`pareto(variation_dir, objectives=[{metric, direction}])`**: ikke-dominerede modeller fra en
  eksisterende variation, som tabel og som markering i PCP'en.

## Fase 4 – vejrfil og periode

- Undersøg i BSim-koden, hvor vejrfiler søges (installationens `Climate\`, modellens mappe, fuld
  sti), og hvilke formater (`.dry`, `.epw`) BSimCLI læser. Dokumentér i `docs/`.
- `list_weather_files()`, `set_weather(path, file)` og `set_period(path, start, end)` (ny fil som
  altid). Periode-felternes format findes i eksemplerne før der skrives.

## Fase 5 – konstruktioner og materialer

- **Research først:** databasen (`.disdb`/`.mdb`) er Access. Det skal afklares, om den kan læses
  uden ekstra driver på en typisk maskine (fx `pyodbc` + Access-driver eller et rent Python-bibliotek),
  og hvordan BSim kobler `CONSTRUCTION_ELEMENT` i modellen til databasen. Kan det ikke lade sig gøre
  sikkert, stoppes og spørges.
- Værktøjer: liste over opbygninger i modellen og databasen, lagopbygning og U-værdi (beregnet
  som BSim, med kildehenvisning), og udskiftning af den opbygning, en eller flere konstruktioner
  bruger (fx alle vinduer mod syd).

## Fase 6 – rapport

- `make_report(run_dir eller variation_dir, room_types, …)`: Word-dokument (python-docx) med
  model (zoner, areal, systemer, skemaer i klar tekst), vejrfil og periode, resultater (tabeller,
  grafer som billeder), tjek mod branchevejledningen og evt. variationens følsomhed.
- Skill `bsim-resultater` opdateres til at tilbyde rapporten.

## Fase 7 – oprydning

- `list_runs(folder)`: kørsler og variationer med alder, størrelse og status.
- `clean_runs(folder, older_than_days, keep_results=True)`: slet rå filer eller hele kørsler.
  Sletter kun i plugin'ets egne kørselsmapper (genkendes på `run.json`/`variation.json`) og viser
  altid, hvad der slettes og hvor meget, før der slettes (`dry_run=True` som standard).

## Ikke med i MCP'en

- BSim-issue om `-nan`-resultater: forberedes med skill'en `bsim-issue-writer`, når Mikkel vil.
