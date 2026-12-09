# bsim-plugin

Et Claude-plugin, der kan læse, ændre og simulere BSim-bygningsmodeller via BSimCLI. Det kan også tjekke modeller mod branchevejledningerne for indeklima og køre parametervariationer med mange varianter parallelt. Pluginnet indeholder en MCP-server og fem skills.

**Krav:**
- Windows
- en lokal BSim-installation med `BSimCLI.exe` (testet med BSim 8.26.12.1)
- [uv](https://docs.astral.sh/uv/)
- Claude Code

Modeller skal være gemt som `.xml`, `.disxml` eller `.bsimxml`. `.dis` (STEP-tekst) understøttes ikke.

## Installation

1. **Installér uv**, hvis det ikke allerede er gjort:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

2. **Fortæl pluginnet, hvor BSimCLI ligger:**

   ```powershell
   setx BSIM_CLI_PATH "C:\Program Files (x86)\BUILD\BSim\BSim 8.26.12.1\BSimCLI.exe"
   ```

   Luk og åbn terminalen og Claude Code igen, så variablen kommer med.

3. **Tilføj marketplace og installér** i Claude Code:

   ```text
   /plugin marketplace add KgNDK/BSimMCP
   /plugin install bsim-plugin@bsim-mcp
   ```

   Har du en lokal kopi af repoet, kan du i stedet bruge `/plugin marketplace add C:\sti\til\BSimMCP`.

4. **Genstart Claude Code og test:** Skriv "Kør bsim_info". Svaret skal vise BSimCLI-stien og BSim-versionen.

Første gang installerer uv selv Python-afhængighederne (`mcp`, `lxml`). Det tager et halvt minut.

**Opdatering:** `/plugin marketplace update bsim-mcp` og genstart.

## Eksempler på opgaver

Giv altid den fulde sti til modellen. Kopier den fra Stifinder med Shift + højreklik → *Kopiér som sti*.

- "Beskriv modellen C:\Projekter\Skole\Kontor.bsimxml"
- "Tjek C:\Projekter\Skole\Kontor.bsimxml mod branchevejledningen. ThermalZone1 er et klasselokale, ThermalZone2 et kontor."
- "Sæt varmesætpunktet til 21 °C, simulér begge versioner og sammenlign varmeforbruget"
- "Hvor mange timer er der over 26 og 27 °C i brugstiden?"
- "Vis en varighedskurve for operativ temperatur og månedligt varmeforbrug"
- "Lav en parametervariation på C:\Projekter\Skole\Kontor.bsimxml: infiltration 0,05–0,35, 1–11 personer og solafskærmning 0,2–0,8, 50 modeller. Hvad betyder mest for timer over 27 °C i brugstiden?"

## Sikkerhed for dine modeller

- **Inputmodellen ændres aldrig.** Ændringer skrives til en ny fil (`model__v2.bsimxml`, `__v3`, …). Den nye fil valideres og sammenlignes med originalen, så kun de ønskede felter er ændret.
- **Simuleringer kører på en kopi** i `runs/<model>_<tid>/` ved siden af modellen. BSimCLI skriver 12–20 MB pr. kørsel. Ligger modellen i OneDrive, kan du bede Claude bruge en lokal `runs_dir`.

## Værktøjer

| Værktøj | Formål |
|---|---|
| `bsim_info` | Viser BSimCLI-stien og BSim-versionen, så forbindelsen kan testes |
| `describe_model` | Kompakt overblik: periode, options, zoner (areal, volumen, systemer), konstruktioner efter placering, resultatlister |
| `list_zones` | Zoner med rum, nabo-rum og alle systemer |
| `get_element` | Ét objekt med alle felter, slået op på reference (`#9`) eller navn |
| `xpath_query` | Generisk XPath-opslag (maks. 50 resultater) |
| `set_value` | Ændrer felter i en **kopi** (`model__v2.xml`); inputmodellen røres aldrig |
| `describe_schedules` | Hvornår systemerne kører, i ord: skemaer, driftstimer pr. år, en uge time for time og delte skemaer |
| `set_schedule` | Ændrer timer, dage, måneder, uger eller dagsprofil for ét system, eller lukker uger (ferie); delte skemaer kopieres først |
| `list_weather_files` | Vejrfilerne i installationens Climate-mappe (station, placering, format, dage) |
| `set_weather` | Skifter vejrfil i en kopi og opdaterer placeringen (LOCATION) som BSim's GUI |
| `set_period` | Sætter simuleringsperioden i en kopi (inden for ét år) |
| `list_constructions` | Modellens opbygninger med lag fra BSim-databasen, antal brugere og U-værdier |
| `search_constructions` | Søg i databasens opbygninger efter sfb eller navn |
| `set_construction` | Giver vægge, tage eller gulve en anden opbygning i en kopi (U regnes som i BSim) |
| `copy_object` | Kopierer et system, skema, en kontrol eller komponent (evt. med egne underobjekter) og sætter kopien på en zone eller et system |
| `remove_object` | Fjerner et system eller skema fra en kopi af modellen, inkl. de dele, intet andet bruger |
| `validate_model` | Tjekker, at referencer og feltlister er konsistente |
| `diff_models` | Forskellen mellem to modeller (ændrede felter, tilføjede/fjernede objekter) |
| `list_result_variables` | De resultatvariabler BSim kan skrive (ude, zone, konstruktion, vindue), og modellens objekt-id'er |
| `run_simulation` | Simulerer en kopi. Valgfrit med `params`, `options` og `variables`. Lange kørsler fortsætter i baggrunden |
| `get_simulation_status` | Status for en kørsel (RUNNING, OK eller fejl med årsag) |
| `summarize_results` | Nøgletal pr. zone: min/maks/middel, timer over 26/27 °C og kWh |
| `results_series` | Kompakte serier til grafer: pr. måned, pr. dag, typisk døgn, varighedskurve eller op til to ugers timer |
| `export_results` | Skriver timeværdierne som en ren CSV i kørselsmappen (til Excel og egne scripts) |
| `check_model` | Tjekker indstillinger pr. zone mod branchevejledningerne for indeklima (nybyggeri/renovering og skoler) og finder åbenlyse modelfejl |
| `check_results` | Overtemperatur (TopMean) og CO₂ i brugstiden mod vejledningernes grænser. Finder også varme, der ikke kan holde sætpunktet |
| `create_variation` | Parametervariation: bygger varianter af en basismodel ud fra fordelinger (interval, værdiliste, normal, tabel, udtryk) med Sobol-, tilfældig eller fuldfaktoriel sampling. Hver variant valideres |
| `run_variation` | Simulerer varianterne parallelt i baggrunden (`workers`). Kan fortsættes; `.g97`/`.s97` slettes efter OK kørsel |
| `get_variation_status` | Fremdrift, estimat og fejlede modeller med årsag |
| `variation_results` | Nøgletal pr. model med tidsfilter → Excel og Data Explorer-fil, min/median/maks og følsomhed (Spearman ρ) |
| `find_value` / `find_value_status` | Målsøgning: den laveste eller højeste værdi af én parameter, der opfylder krav til resultaterne (fx timer over 27 °C ≤ 100), med parallelle simuleringer |
| `variation_pareto` | Pareto-front i en variation: de modeller, der er bedst i kompromiset mellem to eller flere mål |
| `list_runs` | Kørsler, variationer og søgninger i en mappe med status, alder og størrelse |
| `clean_runs` | Frigør plads: rå BSim-logfiler, overflødige genkørsler eller hele mapper (viser først, hvad der slettes) |
| `make_report` | Word-rapport (.docx) af en kørsel: model, skemaer, tjek, nøgletal, grafer og vurdering mod branchevejledningen, evt. med en variation |
| `variation_pcp` | Interaktivt parallelkoordinatplot som én offline HTML-fil: filtrering på akserne eller med min/maks, histogrammer, tabeller over synlige løsninger og TOM-følsomhed (også for det filtrerede udsnit) |

## Skills

- `bsim-modelling`: Arbejdsgang (beskriv → ændr kopi → simulér → sammenlign), modellens opbygning og faldgruber.
- `bsim-tjek`: Tjek mod branchevejledningerne. Den spørger om rumtyper, kører `check_model` og `check_results` og viser fejl og advarsler med kilde og BSim-felt.
- `bsim-resultater`: Nøgletal, overtemperatur, energi og sammenligning af varianter i klare tabeller med dansk talformat og faglige forbehold.
- `bsim-grafer`: Vælger graftype efter spørgsmålet (månedssøjler, varighedskurve, typisk døgn, …), henter data med `results_series` og tegner grafen.
- `bsim-parametervariation`: Oversætter "variér X og Y" til parametre, tester få modeller først, kører resten og præsenterer følsomheden. Erstatter Excel/AutoIt-løsningen BSim Parameter Variation.

## Fejlfinding

| Symptom | Løsning |
|---|---|
| `bsim_info` siger, at BSimCLI ikke er sat op | Sæt `BSIM_CLI_PATH` (trin 2) og genstart Claude Code |
| Værktøjerne mangler i Claude | Kør `/plugin` og se, om `bsim-plugin` er slået til. Tjek, at `uv` virker i en ny terminal |
| Kørsel fejler med `MODEL_LOAD` / exit 30 | Vejr- eller databasefilen findes ikke. Fejlbeskeden viser, hvilken |
| Resultatfilen er tom (`NO_DATA`) | Modellens resultatliste er tom eller fejlstavet. Pluginnet tilføjer selv en standardliste, eller brug `variables` |

## Dokumentation

- `docs/cli-contract.md`: BSimCLI's flag, exitkoder og resultatformat.
- `docs/xml-structure.md`: modellens XML-struktur og skrivning.
- `docs/bsim-systems.md`: systemfelternes enheder og skemalogik (fra BSim-kildekoden).
- `docs/result-variables.md`: resultatvariabler og stavemåde.
- `docs/parameter-variation.md`: parametervariation, og hvordan den svarer til det gamle Excel-ark og scriptet.
- `docs/reference/`: BSimCLI-brugervejledning og tal fra branchevejledningerne med side og citat.
- `docs/progress.md`: udviklingslog.

## Udvikling

```powershell
uv sync
uv run pytest            # tests mærket @pytest.mark.bsim springes over uden BSIM_CLI_PATH
```

Al viden om BSimCLI og XML-formatet ligger i `server/bsim_mcp/adapter/`. MCP-værktøjerne i `server/bsim_mcp/server.py` er et tyndt lag ovenpå.
