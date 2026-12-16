# Fremdrift

## 2026-12-09

### Forberedelse
- PLAN.md gemt fra den indsatte plan.
- BSimCLI: `C:\Program Files (x86)\BUILD\BSim\BSim 8.26.12.1\BSimCLI.exe` (valgt af Mikkel).
- Python: `python` findes ikke på PATH. uv har CPython 3.14.6, og den bruges via `uv run`.
- Eksempler (efter aftale **kopieret** fra BSim-repoet. Kun læsning der, ingen ændringer):
  - `examples/Office2.disxml` (1 zone, 6 rum, med systemer) fra `Tests/Models/Office2`
  - `examples/Testroom.disxml` (2 zoner, ingen systemer) fra `Tests/Models/Testroom`
  - `examples/SBIDATA.disdb`, som modellerne refererer til, fra `.testmodels/`
  - Vejrfil: ikke kopieret. BSimCLI finder selv `Danmark.dry` i installationens `Climate\`.
- BSim-repoet: HEAD `ac97268`. `git status` viser 3 utrackede `.scratch/`-mapper, som fandtes før start. Uændret efter fase 1.

### Fase 1 – Udforskning ✅ (venter på CHECKPOINT 1)
- BSimCLI har ingen `--help`. Flag og exit codes er dokumenteret ud fra kildekoden og verificeret ved kørsler.
- Begge eksempler simulerer med exit 0 på 1–2 s.
- Leverancer: `docs/cli-contract.md`, `docs/xml-structure.md`.
- Ingen tests endnu (der er ingen kode i fase 1), så pytest er ikke kørt før dette commit.

### CHECKPOINT 1 – Mikkels svar
- Zoner er kun THERMAL_ZONE. Gulvareal regnes fra geometrien. Nettovolumen er den indre skal. `u_value` er read-only (den ændres via opbygningen i databasen).
- Resultater "kommer som .txt-fil". **Åbent:** BSimCLI 8.26.12.1 skriver ingen .txt, kun `--results`-TSV samt `.g97`/`.s97`. GUI'en skriver .txt-filer pr. zone fra balancesiden (`DISVIEW/Ts5Prop.cpp` `CBalancePage::DumpLog`). Mikkel er spurgt, hvilken fil der menes.
- **Afklaret:** .txt-filen er `--results`-filen. Mikkel leverede BSim's brugervejledning til BSimCLI (`docs/reference/bsimcli-brugervejledning.md`). Resultatlister (`PARAMS`) kan sættes ind i modellen og vælges med `--params`. Begge dokumenter er opdateret.
- CHECKPOINT 1 godkendt.

### Fase 2 – Plugin-skelet ✅
- Struktur: `.claude-plugin/plugin.json` + `marketplace.json`, `.mcp.json`, `pyproject.toml`, `server/bsim_mcp/` (`server.py`, `adapter/cli.py`), `skills/bsim-modelling/`, `tests/`.
- `.mcp.json` starter `uv run --quiet --project ${CLAUDE_PLUGIN_ROOT} bsim-mcp`. Serveren arver `BSIM_CLI_PATH` fra miljøet.
- **Afvigelse fra planen:** mcp-SDK'en er nu 2.x, hvor FastMCP hedder `MCPServer` (`mcp.server.mcpserver`). API'et er det samme. Afhængigheden er pinnet til `mcp>=2.3,<3`.
- `bsim_info` returnerer stien og BSim-versionen. BSimCLI.exe har ingen versionsressource, så versionen læses fra `BSim.exe` i samme mappe (8.26.12.1).
- Verificeret: pytest 7/7 med BSimCLI og 6 + 1 skip uden. Et stdio-kald præcis som `.mcp.json` gav `tools: ['bsim_info']` og `bsim_version 8.26.12.1`. `claude plugin validate`: passed.
- Mangler hos Mikkel: `BSIM_CLI_PATH` er ikke sat som brugervariabel endnu (`setx`, se README).

### Fase 3 – Adapter-lag ✅
- `adapter/cli.py`: `simulate()` kopierer modellen til en ny kørselsmappe (`<runs>/<model>_<tid>/`) og kører BSimCLI på kopien med timeout (600 s som standard). Exit codes oversættes til navn og besked. Ved fejl tilføjes de sidste linjer fra loggen, hvor BSimCLI skriver den konkrete årsag. Databasen findes, som BSimCLI ville finde den for den *oprindelige* placering, og gives med `--database`, så kopien kan simuleres.
- `adapter/model.py`: lxml. Zoner = THERMAL_ZONE med rum fra både `composed_of` og `behave_like`. Nettovolumen kommer fra den indre skal. Gulvareal er summen af de vandrette flader i laveste niveau af den indre skal. `set_value` afviser `u_value`, `<id>`, ikke-felter og referencer, der ikke findes. `save_as` skriver aldrig over inputfilen. **En gemning uden ændringer er byte-identisk** (ISO-8859-1, CRLF, `<x></x>`, kommentarer).
- `adapter/results.py`: læser `--results`-filen (cp1252, decimalkomma). Resuméet giver pr. objekt min/maks/middel, timer over grænser for °C og kWh-summer for kW.
- Tests: 39 grønne med BSimCLI og 36 + 3 skip uden. Den rigtige kørsel bekræfter, at inputmappen er uændret.
- Rettet: Testroom har 39 kolonner i resultatfilen (ikke 37 som skrevet i fase 1).

### Fase 4 – Læse-værktøjer ✅ (venter på CHECKPOINT 2)
- `describe_model`, `list_zones`, `get_element` (rid eller navn, giver alle ved flertydige navne), `xpath_query` (maks. 50 resultater, med objektet hvert resultat kommer fra).
- `describe_model` på Office2 fylder ca. 2 kB JSON: periode, options i klartekst, vejrfil, database, zoner (areal, nettovolumen, systemer), konstruktioner pr. type (antal, areal, U) og resultatlister.
- `.gitattributes`: model-, database- og datafiler må ikke få ændret linjeskift af git.
- Tests: 50 grønne med BSimCLI og 47 + 3 skip uden. Alle 5 værktøjer er synlige over MCP (stdio).

### CHECKPOINT 2 – tilbagemelding og rettelser
Mikkel testede pluginnet i Claude Code på `Testroom.bsimxml` gemt af 8.26.12.1. Modellen er kopieret til `examples/Testroom_8.26.12.1.bsimxml`.
- **Fejl rettet: zone-medlemskab.** `behave_like`-rum er virtuelle nabo-zoner, ikke en del af zonen (bekræftet i TSBI5). Office2's zone er 19,59 m² og ikke 90,07 m². Nabo-rummene vises nu for sig.
- **Vindue U = 0,23:** Parseren læser det rigtige felt. Det er BSim's egen gemte værdi for vinduet "Hole" (LavE i træramme) i *indervæggen mellem de to zoner*. Den gamle 7.23-model med SBIDATA havde 1,649. **Åbent:** Er 0,23 en BSim-fejl i 8.26.12.1 eller i BSim2011.disdb?
- **U = 5,0/5,7** er BSim's egen beregning: uisoleret beton og `r = 0.04` på begge sider. Formlen er verificeret i en test.
- **Periode til 2011.12.29** er modellens egen `end_time` og bliver ikke klippet af. Resultatfilen har 8712 timer.
- **ThermalZone351 uden systemer** passer: zonen har ingen `has_service` i filen.
- **Forbedringer:**
  - Tal er nu tal, også i get_element og xpath_query.
  - Alle 15 systemtyper har navne, og aktive systemer vises med id.
  - Inaktive systemer vises kun som et antal.
  - Konstruktioner grupperes efter placering (ydervæg, gulv, tag, mellem zoner, mod nabo-rum og klimaskærm for nabo-rum).
- De 8 "(no type)"-konstruktioner i Office2 er gulve og lofter i nabo-rummene (BSim's standard U = 1,0).
- Tests: 61 grønne.
- CHECKPOINT 2 godkendt.

### Fase 5 – Simulering og resultater ✅
- `run_simulation(path, params?, options?, variables?, runs_dir?, timeout_minutes=60)`: Simulerer en kopi i `<modelmappe>/runs/<model>_<tid>/`. Værktøjet venter op til 50 s. Er kørslen ikke færdig, svarer det `RUNNING`, og kørslen fortsætter i baggrunden. Udfaldet skrives til `run.json` i kørselsmappen.
- `get_simulation_status(run_dir)`: giver RUNNING, OK eller fejl med årsag. INTERRUPTED betyder, at serveren blev genstartet midt i en kørsel.
- `summarize_results(run_dir, variable?, object?, thresholds_c?)`: Viser som standard kun zoner, og andre objekter står i en liste. Variabler, der er nul hele perioden, samles i en liste. Svaret for Testroom (v8) fylder ca. 1 kB.
- **Fundet:** En tom resultatliste giver exit 0 uden data (Mikkels v8-model). Pluginnet melder nu `NO_DATA` og tilføjer en standardliste i kørselskopien (Top, qHeating, qVenting, qSunRad, qPeople, qLighting pr. zone). Med `variables` kan man selv vælge.
- Simuleringer tager 0,6–2 s for eksemplerne. Mekanismen til lange kørsler er testet med en falsk BSimCLI.
- Tests: 78 grønne med BSimCLI og 71 + 7 skip uden.

- **Opfølgning: egne resultatlister uden BSim.** Kataloget med 137 variabler er hentet fra `TS97STAT.CPP` og tjekket mod `.g97` og en rigtig kørsel. Det ligger i `docs/result-variables.md`. Værktøjet `list_result_variables` er nyt. `variables` valideres før kørslen med forslag til rettelser. Fundet: vejrobjektet hedder `[Outdoor]`, og vejledningen staver flere navne forkert (Tzfloor, SkyTemp, ...). Tests: 87 grønne.

- **Opfølgning: datapræsentation.** Værktøjerne `results_series` (month/day/profile/duration/hours, højst 2 uger rå timer og 8 objekter) og `export_results` (CSV) er nye. Det samme er skills'ene `bsim-resultater` og `bsim-grafer`. Tests: 94 grønne.

- **Opfølgning: tjek mod branchevejledningerne.**
  - Grundlaget er udtræk med side og citat af to branchevejledninger i `docs/reference/` og systemfelternes betydning fra BSim-kildekoden i `docs/bsim-systems.md`.
  - `adapter/schedules.py` porterer BSim's skemalogik: TIME_DEFINITION, DAY_PROFILE, første matchende skema og `Calendar::wDay`. Dag 1 = mandag er bekræftet for 1990–2040.
  - `adapter/guidelines.py` indeholder grænserne som data med sidetal. `adapter/checks.py` regner zonens effektive værdier ud time for time.
  - Nye værktøjer: `check_model` og `check_results`. Ny skill: `bsim-tjek`. TopMean og Co2 er nu med i standardlisten.
  - Fundet i eksemplerne: Office2 har `people_type = $` (0 W fra personer), og ventilationens `has_input_fan` peger på en RECOVERING_UNIT. Testroom har tidsdefinitioner uden måned og uge, som aldrig er aktive, og et varmesætpunkt på 25 °C.
  - Tests: 101 grønne.

**Dag 1 (fase 1–5) er gennemført.**

### Fase 6 – Skriveværktøjer ✅
- `set_value(path, xpath, value | changes=[...], output_path?)`: skriver altid en ny fil `__v2`, `__v3` osv. Typen tjekkes (tal, enum, reference). `u_value` og `id` afvises.
- Validering: der findes intet XSD (kun EXPRESS i BSim's STEP-kode). I stedet tjekkes referencer, feltlister pr. type og dublerede rid. Den gemte fil læses ind igen og sammenlignes med originalen, og den slettes, hvis andet end de ønskede felter er ændret.
- `validate_model` og `diff_models` er nye.
- Rigtig kørsel: v8-kopi med varmesætpunkt 25 → 21 °C og SITE/co2 350 → 400. Varmeforbruget i ThermalZone183 falder fra 1159,9 til 1020,5 kWh, og CO₂ starter på 400. Testfilen ligger i `runs/checkpoint3/`.
- Tests: 113 grønne med BSimCLI og 104 + 9 skip uden.
- CHECKPOINT 3 godkendt: `__v2` åbner i BSim 8.26.12.1, viser de nye værdier, og BSim giver samme retning.

### Fase 7 – Skill ✅
- `skills/bsim-modelling/SKILL.md` indeholder grundregler, arbejdsgang (beskriv → ændr kopi → simulér → sammenlign), modellens opbygning med rettelserne fra checkpoints, `set_value`-regler, resultater og faldgruber.
- `tests/test_skills.py` tjekker, at alle skills har frontmatter, og at hvert værktøj, de nævner, findes i serveren.

### Fase 8 – Installation ✅
- README er skrevet færdig: installation, eksempler, sikkerhed, værktøjer, skills, fejlfinding og dokumentation.
- Kontrakttests mod BSimCLI er mærket `@pytest.mark.bsim` (springes over uden BSIM_CLI_PATH).
- Pushet til det offentlige repo KgNDK/BSimMCP efter aftale.
- CHECKPOINT 4 godkendt (2026-12-09): Pluginnet blev installeret fra GitHub i en frisk session og løste en opgave fra ende til anden: tjek → ret i kopi → simulér begge → tabel og graf.

### Rettelser efter CHECKPOINT 4
- `check_results` melder `varme`, når rummet ligger > 2 °C under varmesætpunktet i mindst 50 timer med varme. Den tæller, hvor mange af timerne varmen gav al den effekt, BSim stiller til rådighed (udekompenseret, `SIMREG.CPP:401-410`). Det forklarer ThermalZone183 i Testroom: 1 kW (60 W/m²) giver ca. 0,8 kW ved vinterens udetemperaturer, og rummet når ned på −2 °C.
- Uden personer er brugstiden ukendt. Perioderne får status `ikke vurderet` uden tilladte timer, så "højst 100" ikke vises misvisende.
- Fejlen "ingen personer" har nu en kilde.
- README og skills beder om den fulde sti til modellen i stedet for at søge på disken.

## Version 0.0.1 (2026-12-09)
- Første version: 16 MCP-værktøjer, 4 skills, installeret og testet fra ende til anden ved CHECKPOINT 4.

## Version 0.1.0: parametervariation (2026-12-09)
- Erstatter BSim Parameter Variation (Excel + AutoIt + Python) med fire værktøjer: `create_variation`, `run_variation`, `get_variation_status` og `variation_results`. Skill: `bsim-parametervariation`. Spec og kilder: `docs/parameter-variation.md`.
- Valg ved opstart:
  - Parametre defineres som fordelinger.
  - Sobol fra scipy (ikke Excel-arkets frø).
  - `.g97`/`.s97` slettes efter OK kørsel. BSimCLI 8.26.12.1 sletter dem ikke selv (kontrolleret).
- Fordelingerne giver præcis samme værdi pr. frø som eksemplerne i `Parameter_variation_formula_examples.xlsx` (testet kolonne for kolonne).
- Parallel kørsel er testet med Testroom (4 samtidige = samme tid som 1) og med brugerens `Baseline.xml`. Én hængning ved opstart førte til forskudt start og en vagt, der bruger CPU-tid.
- Databasen findes ud fra basismodellens mappe (ny `database_from` i `cli.start`).
- Afhængigheder: scipy og openpyxl.

## Version 0.2.0: PCP og NaN-resultater (2026-12-09)
- `variation_pcp` skriver et interaktivt parallelkoordinatplot som én offline HTML-fil, porteret fra brugerens Dash-værktøj `PlotlyPCP.py`. Indeholder histogrammer, filtre, tabeller og TOM-følsomhed (Python for alle data, JavaScript for de synlige). Den nye afhængighed plotly bruges kun til plotly.js.
- TOM-porten er kontrolleret mod de originale funktioner og mellem Python og JavaScript (`docs/parameter-variation.md`).
- **Fund:** BSimCLI giver af og til exit 0 med `-nan` i alle værdier (1–4 % af kørslerne, også én ad gangen). Det fanges nu som `NAN_RESULTS`, og variationen kører modellen igen. Det bør meldes som et BSim-issue.
- Forsøg med en databasekopi pr. kørsel (`own_database` i `cli.start`) ændrede ikke noget. Parameteren er beholdt, men bruges ikke som standard.

## v0.3 – plan og fase 1 (kopiér og fjern objekter)
- Plan: `docs/plan-v0.3.md` (7 faser, checkpoints A–C).
- `set_values` udgår, fordi `set_value(changes=[...])` allerede samler flere ændringer i én fil.
- Om et referencefelt er en liste eller én reference, er læst ud af BSim's klasser (`DISMDL/*.h`, kun læst): `tools/ref_fields_from_bsim.py` → `adapter/ref_fields.json` (106 typer), tjekket mod alle eksempler.
- `copy_object` (overfladisk eller `deep`, `attach_to`) og `remove_object` (`cascade`, delte objekter bevares) er tilføjet. Verifikationen efter gemning kræver præcis de forventede objekter og felter.
- Verificeret med BSimCLI på Office2: kopieret belysning giver 2× qLighting, en dyb kopi med halv last 1,5×, og en fjernet belysning 0 (`docs/xml-structure.md`).
- Note: BSim-repoet har en ændring i `.vscode/settings.json` fra kl. 09:26 (farver). Den er ikke fra pluginarbejdet og er ikke rørt.

## v0.3 fase 2 – skemaer
- `describe_schedules`: skemaer i ord, driftstimer og fuldlasttimer, delte objekter og en uge time for time (januar, og juli hvis den er anderledes).
- `set_schedule`: timer, dage, måneder, uger, dagsprofil og `close_weeks`. Delte SCHEDULE-, TIME_DEFINITION- og DAY_PROFILE-objekter kopieres først, så kun det valgte system ændres. Uændrede værdier afvises, før der kopieres.
- **Fund:**
  - BSim afviser en DAY_PROFILE med 0 % hele døgnet (`SIMBUILD.CPP:247-254`). Den første idé til ferie (et 0 %-skema forrest) virkede derfor ikke. Ferie laves i stedet ved at tage ugerne ud af tidsdefinitionerne.
  - BSim har ingen helligdage.
  - Office2's "All winter" (måned 1-4 10-12 + uge 1-53) er aktiv hele året. `describe_schedules` markerer den slags.
- Verificeret med BSimCLI: timenummereringen ("9-16" = timerne 9–16) og lukkede uger (0 i ugerne, resten uændret).

## v0.3 fase 3 – målsøgning og Pareto
- `find_value` og `find_value_status`: parallel intervalindsnævring mod krav (max/min på nøgletal med tidsfilter) og rapport om ikke-monoton effekt. Kører i baggrunden.
- `variation_pareto`: ikke-dominerede modeller i en variation, også skrevet som `pareto.csv`.
- `variation.write_variant` er trukket ud af `create`, så variation og målsøgning verificerer modelkopier ens.
- Verificeret med BSimCLI på Office2 (0,08 kW på 9 kørsler) og brugerens Baseline (6 personer på 7 kørsler).

## v0.3 fase 4 – vejrfil og periode
- `list_weather_files`, `set_weather` (opdaterer LOCATION som BSim's GUI) og `set_period` (ét år). Detaljer og kilder i `docs/weather-period.md`.
- Vejrfilens binære header er læst ud fra `SIT2.h` og verificeret på alle fem installerede filer.
- **Fund:**
  - Simuleringen bruger modellens LOCATION, ikke vejrfilens. Testroom_8.26.12.1 har DRY2025 med en gammel placering. `check_model` melder nu "placering".
  - BSimCLI's resultatfil dækker kun det første kalenderår. En periode over nytår gav kun 2011, og 2012 lå i en separat `#12.g97`. `set_period` afviser derfor perioder over nytår. Kandidat til et BSim-issue.
- Verificeret med BSimCLI: den nye vejrfil bruges (ExtTmp 9,59 → 8,21), placeringen påvirker solen, og en sommerperiode giver 2208 timer.

## v0.3 fase 5 – konstruktioner fra databasen
- `list_constructions`, `search_constructions` og `set_construction`. Detaljer og kilder i `docs/constructions.md`.
- Databasen (Access 97/2000) læses med access-parser 0.0.6 (Apache-2.0), kun til læsning. Ingen driver kræves. Krydstjekket række for række mod 32-bit Jet ODBC: identisk for de tabeller, der bruges. `glazing_material` i Jet 3-filer læses forkert, så vinduer er udeladt.
- Verificeret: vores tykkelse, modstand og U er lig BSimCLI `--resave` for alle konstruktioner, også ved et nyt element.
- Kataloget over resultatvariabler følger den installerede BSim 8.26.12.1. BSim-checkouten står på `dev-fixes-for-8.26.12.1` med `TopMin`/`TopMax` (BSim-commit aef0ace), som ikke findes i den installerede `tsbi5.dll`. Testen accepterer nu nyere navne i kildekoden, når de mangler i den installerede version.

## v0.3 fase 6 – Word-rapport
- `make_report(run_dir, room_types, klasse, variation_dir, title, output_path)` i `server/bsim_mcp/report.py`. Den bygger kun på pluginets egne værktøjer, så rapporten siger det samme som de gør.
- Nye afhængigheder: python-docx (MIT) og matplotlib (PSF-baseret licens). Graferne er PNG; plotly kan ikke eksportere billeder uden kaleido/Chrome.
- Gennemset visuelt (Word → PDF) for Office2 og brugerens Baseline med variation. Tal skrives med dansk decimalkomma og lister med " / ".
- Observeret: én enkelt kørsel af Baseline gav NAN_RESULTS. `run_simulation` prøver ikke selv igen (det gør kun variationer), og rapporten afviser en sådan kørsel.

## v0.3 fase 7 – oprydning
- `list_runs` og `clean_runs` (`adapter/housekeeping.py`). Der ryddes kun i mapper med pluginets markører (`run.json` med status/exit_code, `variation.json` med models/runs, `search.json` med xpaths/evaluations). Kørende eller netop ændrede mapper (10 min) springes over, og `dry_run=True` er standard.
- Aktivitet måles på filtider, ikke mappetider (en sletning ændrer mappens tid). For variationer og søgninger tæller kun spec, `runs/` og `models/`, så nyskrevne resultattabeller og rapporter ikke blokerer.
- Verificeret på en kopi af brugerens Baseline-variation: 490 overflødige genkørsler (351 MB) og rå logfiler blev fjernet, 395 → 33 MB, og `variation_results` gav samme resultat før og efter.

## Version 0.3.0 (2026-12-09)
- Udgivet med faserne 1–7 ovenfor: kopiér/fjern objekter, skemaer, målsøgning og Pareto, vejrfil og periode, konstruktioner fra databasen, Word-rapport og oprydning.

## Version 0.3.1 (2026-12-09)
- README skrevet om efter mønster fra velbesøgte projekter: pitch og badges, billede fra en rigtig rapport, funktioner grupperet efter formål, eksempler, mermaid-diagram, sammenklappelige værktøjslister, FAQ og kendte begrænsninger. Billedet ligger i `docs/images/rapport.png`.
- Rapportens varighedskurve: etiketterne for 26 og 27 °C har hvid baggrund, så linjen ikke krydser teksten.

## v0.4 – plan og fase 1 (annotations, serverbeskrivelse, fejl, protokoltest)
- Plan i `docs/plan-v0.4.md` (punkt 1–11 fra gennemgangen af MCP-protokollen). Undersøgt i SDK'et mcp 2.3.0 med prototyper: fejl kræver `ToolError`, synkrone værktøjer kører i en tråd, elicitation i protokol 2026-07-28 kræver `Resolve`/`Elicit`, `-> dict` giver intet outputskema, logging er forældet (SEP-2577).
- `tool(kind, title)` i `server.py` registrerer alle 37 værktøjer med dansk titel og annotations ud fra typen read/write/run/delete. Python-funktionerne returnerer stadig `{"ok": ...}`; kun MCP-laget rejser `ToolError` (isError). `get_simulation_status` er undtaget: en fejlet kørsel er et svar.
- Serveren melder titel, version (fra pakken), hjemmeside og instruktioner til klienter uden skills.
- `tests/test_protocol.py`: in-memory-klient i protokol 2026-07-28 og 2025-11-25 samt en rigtig stdio-proces.

## v0.4 fase 2 – stop og fremdrift
- `cli.cancel`, `cli.stop_group`/`release_group`: en kørsel kan stoppes (status CANCELLED), og en variation eller søgning kan stoppes som gruppe. Kørende BSimCLI dræbes, nye starter ikke. I en variation får de resterende modeller status CANCELLED og kan fortsættes med `run_variation`. En søgning får tilstanden `cancelled`.
- Nyt værktøj `stop(folder)` (type "stop": destruktiv, idempotent).
- MCP-versionerne af `run_simulation`, `run_variation` (nu med `wait_seconds`) og `find_value` er async: de sender progress, mens de venter, og hvis klienten annullerer kaldet, stoppes kørslen. Python-funktionerne er stadig synkrone.
- **Fejl fundet og rettet:** På Windows fejler `os.replace`, når en anden tråd netop læser målfilen ("Access is denied"). En statuslæsning lige efter `run_variation` dræbte variationens arbejdstråd. `adapter/jsonfile.py` skriver og læser nu `run.json`, `variation.json` og `search.json` med genforsøg i op til 5 s.
- Verificeret med Office2 med 600 tidsskridt pr. time (ca. 9 s pr. kørsel): stop af en kørsel og af en variation, fortsættelse, progress-beskeder og annullering af kaldet (BSimCLI stoppes, status CANCELLED).

## v0.4 fase 3 – prompts og completions
- `server/bsim_mcp/extras.py` (registreres, når `server.py` importeres): prompts `simuler`, `tjek`, `rapport`, `sammenlign`, `variation` og `oprydning` med danske titler og argumentbeskrivelser. Hver prompt skriver kun opgaven; værktøjerne gør arbejdet.
- Completions:
  - stier til modeller, kørsler og variationer (mapper med `run.json`/`variation.json` først)
  - rumtyper pr. zone (zonenavnene læses fra den valgte model, fx `ThermalZone246=kon` → `ThermalZone246=kontor`)
  - klasser
- Testet i begge protokolversioner (`tests/test_extras.py`).

## v0.4 fase 4 – resources
- Faste ressourcer:
  - `bsim://guidelines`: markdown genereret fra `guidelines.py` med kilder
  - `bsim://variables` og `bsim://weather`
  - `bsim://docs/<navn>` for alle dokumenter i `docs/` og `docs/reference/` undtagen planer og udviklingslog
- Skabeloner `bsim://model/{+path}` (som `describe_model`) og `bsim://run/{+run_dir}` (status og nøgletal). Stierne er fritaget for SDK'ets tjek af absolutte stier, men kun en eksisterende modelfil (.xml/.disxml/.bsimxml) eller en mappe med `run.json` læses; ellers `ResourceNotFoundError`. Completion af stierne virker også for skabelonerne.

## v0.4 fase 5 – bekræftelse før sletning (elicitation)
- MCP-versionen af `clean_runs` har en resolver-parameter (`Annotated[ElicitationResult[ConfirmDelete], Resolve(_ask_clean)]`). Ved `dry_run=False` laver den selv en prøvevisning og spørger brugeren, før der slettes: "Slet N elementer (X MB) …?" med op til 10 mapper. Et nej, afvis eller annuller sletter intet og giver `deleted: 0`. Et ja giver `confirmed_by_user: true`.
- Der spørges ikke ved en prøvevisning, når der intet er at slette, eller når klienten ikke kan spørge. I det sidste tilfælde gælder reglen fra v0.3: prøvevisning først.
- **SDK-detaljer, fundet ved test:**
  - `ElicitationResult[T] | None` genkendes ikke som union, så et nej bliver en værktøjsfejl. Annotationen skal være `ElicitationResult[T]` uden `| None`.
  - Når resolveren returnerer `None`, får værktøjet `AcceptedElicitation(data=None)`.
- Testet i begge protokolversioner (`tests/test_housekeeping.py`).

## v0.4 fase 6 – strukturerede svar
- Alle værktøjer sender svaret som `structuredContent` og har et `outputSchema`. Som standard er det et åbent objekt (`dict[str, Any]`).
- `server/bsim_mcp/schemas.py` har præcise skemaer som TypedDict med `extra="allow"` for `bsim_info`, `list_zones`, `get_simulation_status`, `summarize_results`, `get_variation_status`, `find_value_status`/`find_value` og `list_runs`. Kun felter, der altid kommer ved succes, er påkrævede. TypedDict er valgt frem for BaseModel, fordi en model tilføjer manglende valgfrie felter som `null`.
- Verificeret mod rigtige svar fra en Office2-kørsel, variation og målsøgning: alle valideres, og intet felt forsvinder eller tilføjes. Protokoltesten tjekker, at `structuredContent` er lig tekstsvaret i begge protokolversioner.
- `tool()` sætter returtypen på wrapperen (`__signature__` med `eval_str=True`) og `structured_output=True`. Python-funktionerne er uændrede.

## v0.5 – grundlag for evaluering
Planen ligger i `docs/plan-v0.5.md`, og fremgangsmåden er beskrevet i `docs/evaluation.md`.

**Fase 1, sessionslog:** `tool()`-wrapperen skriver én JSONL-linje pr. MCP-kald, når `BSIM_MCP_LOG` er sat. Linjen har tidspunkt, session, version, værktøj, argumenter, varighed, ok/fejl, status og svarets længde. Python-funktionerne logger ikke, og en log, der ikke kan skrives, får aldrig et kald til at fejle.

**Fase 2, NAN_RESULTS:** `cli.start(nan_retries=n)` kører BSimCLI igen i samme kørselsmappe. `run_simulation` bruger to genforsøg. Variationer og målsøgning har deres egne genforsøg og er uændrede.

**Fase 3, fejlkatalog:**
- `eval/faults.json` er et eksempel på Office2 med 8 fejl i 3 varianter og Office2's egne fejl som kendte fund.
- `tools/inject_faults.py` laver varianterne med `set_value`, `copy_object` og `remove_object`. Den skriver facit og SHA-256 og verificerer, at to builds giver samme bytes.
- `--map` viser, at 6 af 8 fejl fanges af reglerne. `HEATING/max_power` og `VENTING/max_air_change` kræver skøn.
- Tjekkene i `checks.py` er 19, ikke 17: `udluftningssætpunkt` og `kølingssætpunkt` er to, og `areal` er med.

**Fase 4, fundformat:**
- `bsim_mcp/findings.py` indeholder opgaveteksten og `<fund>`-formatet. Det bruges af den nye prompt `fejlfind` og af harnessen.
- `tools/evallib.py` scorer med maksimal matchning på zone og felt. Fund i grundmodellen tælles som kendte, gentagne fund som dubletter.

**Fase 5, harness:**
- `tools/eval_harness.py` har tre betingelser: `mcp`, `xml` og `regler`.
- Isolationen er afprøvet på `system/init`:
  - `--setting-sources project` fjerner brugerens plugins.
  - `--strict-mcp-config` alene fjerner også pluginets egen server, så den gives med `--mcp-config` (med log), mens skills kommer fra `--plugin-dir`.
  - Uden `--strict-mcp-config` kommer claude.ai-connectorerne med.
- Afprøvet med én rigtig session (Haiku, V01, 9 ture, 0,014 USD): 8 MCP-kald blev logget, og fund og forbrug blev læst rigtigt.

## Version 0.5.0 (2026-12-10)
- Udgivet med faserne 1–5 ovenfor. Testsuiten er grøn med BSimCLI 8.26.12.1.
- Den gamle fejl i pytest-cachen (`tests/data/Testroom_48h_res.txt`) var fra før fixturen blev omdøbt (pytest samlede `test*.txt` som doctest). Den forsvandt ved næste fulde kørsel.

## Version 0.5.1 (2026-12-10) – IFC og plantegninger
Plan i `docs/plan-v0.5.1.md`, detaljer i `docs/ifc-drawings.md`. Lavet på grenen `v0.5.1`.

- **Nye værktøjer:** `read_ifc`, `ifc_spaces`, `ifc_element`, `compare_ifc` og `read_drawing`, i alt 43 værktøjer.
- **Nye afhængigheder:** ifcopenshell 0.9 (LGPL-3.0), pdfplumber (MIT) og pypdfium2 (Apache-2.0/BSD). Alle har hjul til Python 3.14.
- **Testgrundlag:** IFC-testbygningen og plan-PDF'en laves i testene med IfcOpenShell og matplotlib (`tests/ifc_fixture.py`, `tests/drawing_fixture.py`), så der ikke er downloadede filer i repoet.
- **Fund undervejs:**
  - `ifcopenshell.api.unit.assign_unit` giver millimeter som standard. Adapteren omregner altid med projektets enheder.
  - Rum er *aggregeret* til etagen (ikke *contained*), så etagen findes via `get_aggregate`.
  - pdfplumbers `extract_text_lines` slår tekst på samme højde sammen på tværs af rum ("1.01 Mødelokale 1.02"). Linjerne bygges derfor selv ud fra ordene og deles ved store mellemrum.
  - Sessionsloggen gemmer kun antallet af billeder i et svar, ikke billedernes data.
- **Skill og instruktioner:** `bsim-modelling` og serverens instruktioner nævner arbejdsgangen. Rumtyper kan foreslås ud fra IFC's anvendelse eller tegningens rumnavne og bekræftes af brugeren.
- **Tests:** 249 grønne med BSimCLI 8.26.12.1.

## Version 0.5.2 (2026-12-11) – alle systemer, styringer og ugeplaner
Lavet på grenen `v0.5.1`, så `main` og `v0.5.0` forbliver frosset til evalueringen. 359 tests grønne med BSimCLI 8.26.12.1.

### add_system (2026-12-11)
- **Problem:** Agenten kunne ikke sætte et system på en zone, som ikke allerede havde et. Den svarede "Persontypen og udstyret findes ikke i modellen endnu, så de skal oprettes i BSim". `copy_object` kræver et objekt at kopiere. I en ny BSim 8.26-model er alle systemer tomme, inaktive pladsholdere (`has_component = $`), og en model kan helt mangle PEOPLE.
- **Nyt værktøj:** `add_system(path, zone, kind, values, hours, days, months, weeks, profile, name, also_if_present)`, i alt 44 værktøjer.
  - Laver komponent, kontrol, tidsdefinition og for personer en persontype (`adapter/systems.py`).
  - Fylder en pladsholder ud og slår den til, ellers lægges et nyt SYSTEM på zonen.
  - Typer: personer, udstyr, lys, infiltration, varme, køling, udluftning og ventilation (med indblæsnings- og udsugningsventilator og varmegenvinding).
  - Ikke med: blanding, fugt, solafskærmning, skodder, vinduesåbning, gulvvarme og varmepumpe.
- **Skabeloner:** Feltrækkefølgen er fra BSim 8.26's `_p[]`-lister (DISMDL/CMPCTL2.h, SYST.h). Har modellen allerede objekter af typen, bruges deres feltliste, så en ældre model forbliver ensartet (`validate_model`).
  - Persontypen er den, BSim 8.26 selv laver: 100 W, 0,06 kg/h, 20,4 l/h CO₂ og 41 W latent. Findes der en i modellen, genbruges den.
  - Køling styres af HEATING_CTRL med `min_power = max_power` (fuld effekt uanset udetemperatur) og sætpunkt 26 °C.
- **Hovedværdien skal gives:** antal personer, kW, luftskifte eller m³/s. Agenten skal ikke gætte den.
- **Brugstid:** Standard er man–fre 8–17. Varme, køling og infiltration kører hele året. En ens tidsdefinition genbruges.
- **Reparation:** Et personsystem uden persontype (`people_type = $`, fx Office2) får en persontype. Resten ændres ikke.
- **Verificeret med BSimCLI 8.26.12.1:** Alle otte typer er tilføjet Testroom (begge formater) og kørt.
  - qPeople = 2 × (100 + 41) W, og udstyr og lys giver deres kW.
  - Kølingen når −1,5 kW og er slukket under sætpunktet.
  - CO₂ stiger, og ventilation, udluftning og infiltration giver varmetab.
- **Hints:** `check_model`'s rettelsesforslag, serverens instruktioner og skillene `bsim-modelling` og `bsim-tjek` peger nu på `add_system`. Skillene siger, at intet skal oprettes i BSim.

### Alle systemer og styringer (2026-12-11)
- **Ønske:** "Vi skal kunne dække alle systemerne og vi skal dække alle control mulighederne".
- **Katalog:** `adapter/system_catalog.py` beskriver som data alle 15 systemtyper og alle de styringer, TSBI5 accepterer for hver, med felter og standardværdier fra BSim's kilde. Kortlægningen med fil:linje ligger i `docs/reference/bsim-systems-spec/` og `docs/bsim-systems.md` afsnit 8.
- **`add_system`** (motoren er `adapter/systems.py`):
  - Nye typer: fugt, blanding, gulvvarme/-køling (FLOOR_HT + FLOOR_HT_CTRL + 2 FHT_DATA), varmepumpe (laver DESIGN_PARM) samt solafskærmning og skodder på vinduer.
  - Vinduessystemer sættes på et vindue eller på alle en zones udvendige vinduer.
  - `control` vælger styringen:
    - lys: light/daylight
    - varme: thermostat/floor
    - køling: thermostat/fan_coil
    - ventilation: 8 styringer
    - solafskærmning: shading/sensor/blind/glare
  - Felter på delobjekter gives som `rolle/felt`.
  - Varme og køling kræver nu et sætpunkt.
- **Nyt værktøj `set_control`:** skifter styringen på et eksisterende system, eller lægger en ny periode med egen tid foran de andre (`new_schedule`). Der er nu 45 værktøjer.
- **Tjek, der svarer til BSim's fejl:**
  - gulvvarmens lag skal være mellem 1 og antal lag − 1 (lagene læses i databasen)
  - dagslysstyring kræver `sf1`-`sf3` på et vindue
  - blind/glare kræver REF_POINT med SOLAR_LIGHT_FACTOR
  - blanding kan ikke komme fra zonen selv
  - fugtmodel 1/2 kræver `water`
  - RAC kræver `min_supply_ratio`, fordi GUI-standarden 0 giver ingen luft
- **WINREG** bruges ikke af simuleringen. Vinduesåbning henvises til udluftning med `natvent` og `a_frac`.
- **Verificeret med BSimCLI 8.26.12.1:** Alle 29 kombinationer af system og styring er kørt på Testroom (`test_systems.py::test_real_run`). Hver gav OK, og den relevante resultatvariabel var forskellig fra 0:
  - qMixing, xLoad, WaterTempSupply/qHeatCool, qHeatPump/El, SolarShd, vbAngle, Shutter, VentOfrac og InVol
  - `set_control` er kørt på Office2

### Ugeplan: set_week_schedule (2026-12-11)
- **Ønske:** "kan vi også lave time schedule". Tid kunne i forvejen sættes pr. periode (`add_system`, `set_schedule`, `set_control new_schedule`), men ikke som en hel ugeplan i ét kald.
- **Nyt værktøj:** `set_week_schedule(path, system, periods, close_weeks)`. Der er nu 46 værktøjer.
  - Erstatter alle systemets perioder med listen i rækkefølge, og den første, der passer, vinder.
  - Hver periode får egen tid og dagprofil, egne styringsværdier eller en anden styringstype, eller den beholder den nuværende styring.
  - Uden `control` er den nuværende styrings værdier udgangspunktet, så natsænkning kun behøver `set_point`.
  - Gamle skemaer, styringer og tider, som intet andet bruger, fjernes.
  - Svaret viser timer pr. år pr. periode og advarer, når en periode aldrig kører.
- **Rettelse:** `weeks` uden `months` tømmer nu standardmånederne i `add_system`, `set_control` og `set_week_schedule`. Før gav BSim's regel "måneder ELLER uger" drift hele året.
- **Verificeret med BSimCLI 8.26.12.1:**
  - Personer på hverdage 8-17 og lørdag 10-15 med 50 % giver netop halv last om lørdagen (`test_week_schedule_real_run`).
  - Office2 med natsænkning, sommerlukning, ugeplan for personer og natkøling + VAV gav en OK kørsel.

## Version 0.6.0 (2026-12-11) – vinduestyper og geometri
Lavet på grenen `vinduer` fra `main`. 387 tests grønne med BSimCLI 8.26.12.1.

### search_windows og set_window
- **Problem:** Vinduer kunne ikke få en ny type fra databasen, og rudens U, g og lystransmittans kunne ikke ses. Agenten måtte gætte mellem "LavE i træramme", "SuperLavE-Kr i træramme" og "SuperLavE-Kr i Alu/træ".
- **Nye værktøjer:** `search_windows` viser typerne med rude (Ug, g, LT, ψ), karm og panel og det U, hver type giver bestemte vinduer. `set_window` skifter typen i en kopi og skriver hvert vindues U.
- **Fra BSim's kilde:** U = (A_glas·Ug + omkreds·ψ + A_karm·U_karm + A_panel·U_panel)/A, med karmen som fladen krympet med karmbredden. Detaljer i `docs/windows.md`.
- **Verificeret:** U regnes præcis som BSim har gemt for 18 af Office2's 20 vinduer. `glazing_material` i BSim2011.disdb læses identisk med Jet ODBC (37 rækker).
- **Fundet:** "LavE i træramme" (31.01.12) peger på en rude, der ikke findes i BSim2011.disdb, og afvises. `BSimCLI --resave` regner ikke vinduers U om; simuleringen gør.

### build_model
- **Problem:** M2–M4 kunne ikke bygges, fordi pluginet ikke kunne tegne rum.
- **Nyt værktøj:** `build_model` tegner en ny model af kasseformede rum: zoner, fælles vægge og dæk, adiabatiske sider (naborum med `behave_like`), vinduer og udhæng. Projekt, vejr, database og typer kommer fra en skabelon. Detaljer i `docs/geometry.md`.
- **Verificeret med BSimCLI 8.26.12.1:** Office2's kontor bygget med værktøjet giver samme operative temperatur som originalen i alle 8.712 timer. Nettoareal og -volumen er præcis BSim's indre skal.
- **Begrænsning:** Rum, der rører hinanden, skal dele hele sider.

### Opstart
- `.python-version` (3.14): `uv` valgte en 32-bit Python, som `ifcopenshell` ikke findes til, og serveren startede ikke.

## Version 0.6.1 (2026-12-14) – nye opbygninger, materialer og vinduestyper i databasen
Lavet på grenen `konstruktioner` fra `vinduer`.

- **Ønske:** "lave nye konstruktioner ud fra materialerne i biblioteket" og "automatisk lave nye
  konstruktioner og ligge dem ind i databasen".
- **Fundet i BSim's kilde:** BSimCLI sletter lag og materialer i modellen før kørsel
  (`Building::RemoveDBElements`, `DISMDL/SPAC2.cpp:456`) og henter alle opbygninger fra databasen
  efter sfb. `docs/constructions.md` sagde før, at lag i modellen blev brugt. Det er rettet.
- **Database-skrivning:** `adapter/dbwrite.ps1` læser og skriver `.disdb` med Jet 4.0 OLE DB i
  32-bit PowerShell (findes i alle Windows), alle rækker i én transaktion. Som standard skrives i
  en kopi af databasen ved siden af den nye model, som peges på kopien; `in_place=true` skriver i
  modellens egen database efter backup.
- **Nye værktøjer (nu 48):** `search_materials` (konstruktion, rude, karm), `make_material`,
  `make_construction` (lag af eksisterende eller nye materialer) og `make_window` (rude, ψ, karm,
  panel; eksisterende eller nye materialer).
- **Glasdata fra Access 97:** SBIDATA's `glazing_material` læses nu med Jet-driveren. Med
  modellens egen database passer U for alle 20 vinduer i Office2 (før 18 med BSim2011.disdb; den
  gamle forklaring på de to sidste var forkert).
- **Verificeret med BSimCLI 8.26.12.1:**
  - Ny væg (MCP.001): `--resave` giver samme R, tykkelse og U; loggen deler isoleringen i 5 × 0,05 m.
  - 31.01.10 bygget som ny vinduestype giver præcis samme kørsel som originalen; g 0,25 i stedet
    for 0,71 skalerer solindfaldet med g.
- **Fælde:** 31.01.10 i SBIDATA har 50 % træpanel. En ny type uden panel giver dobbelt sol ind.

## Version 0.6.2 (2026-12-16) – adiabatiske sider vender mod egen zone
Lavet på grenen `konstruktioner`.

- **Ønske:** at en indvendig væg kan være adiabatisk, uden at der skal være et rum på den anden side.
- **Fundet i BSim's kilde:** hver termisk zone er registreret blandt bygningens celler
  (`SIMBUILD.CPP:739`, "To be able to find FaceSide facing tz"). En finish med `facing` = zonen
  virker derfor. Den tidligere note i `docs/geometry.md` om, at den "sandsynligvis ikke" virkede,
  var forkert.
- **build_model:** en adiabatisk side er nu som standard én flade, hvis yderside vender mod rummets
  egen zone (finish "Facing", typen `internal_wall`/`internal_floor`). Der laves ikke længere et
  naborum. Naborum kan stadig vælges med `adiabatic_as="neighbour"`.
- **describe_model / check_model:** sådan en flade vises som `facing zone (<zone>)` og tælles ikke
  som klimaskærm.
- **Verificeret med BSimCLI 8.26.12.1:** Office2's kontor genopbygget med siderne mod egen zone og
  med naborum. Begge varianter giver samme operative temperatur som originalen i alle 8.712 timer
  (forskel < 1e-9). 416 tests grønne.
