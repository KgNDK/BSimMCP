<div align="center">

# BSimMCP

**Tal med dine BSim-modeller.**<br>
Et Claude-plugin, der læser, ændrer, simulerer og vurderer BSim-bygningsmodeller gennem BSimCLI.

[![Release](https://img.shields.io/github/v/release/KgNDK/BSimMCP?label=version)](https://github.com/KgNDK/BSimMCP/releases)
![Platform](https://img.shields.io/badge/platform-Windows-0078D6)
![BSim](https://img.shields.io/badge/BSim-8.26.12.1-2E7D32)
![Python](https://img.shields.io/badge/python-%E2%89%A53.11-3776AB)
![MCP](https://img.shields.io/badge/MCP-38%20v%C3%A6rkt%C3%B8jer-6E56CF)

[Hurtig start](#hurtig-start) ·
[Hvad kan den?](#hvad-kan-den) ·
[Eksempel](#et-eksempel) ·
[Sådan virker det](#sådan-virker-det) ·
[Værktøjer](#værktøjer) ·
[FAQ](#faq-og-fejlfinding)

<img src="docs/images/rapport.png" alt="Uddrag af en rapport lavet med make_report: nøgletal, månedligt varmeforbrug, varighedskurve, vurdering mod branchevejledningen og følsomhed fra en parametervariation" width="900">

<sub>Uddrag af en Word-rapport, som pluginnet har lavet ud fra en simulering og en parametervariation med 80 modeller.</sub>

</div>

---

Du beskriver opgaven på almindeligt dansk, og Claude gør resten:
- finder de rigtige felter i modellen
- laver ændringen i en **kopi**
- kører BSimCLI og læser resultaterne
- sammenholder dem med branchevejledningerne for indeklima

Din inputmodel bliver aldrig ændret.

```text
Du:     Hvor mange personer kan kontoret have, før der er over 150 timer over 27 °C i brugstiden?
Claude: 6 personer giver 127 timer; 7 personer giver 156. Fundet med 7 simuleringer på 6 sekunder.
```

## Hvad kan den?

| | |
|---|---|
| 🔍 **Forstå en model** | Zoner, arealer, konstruktioner med U-værdier, systemer og skemaer i klar tekst ("hverdage kl. 08–17, jan–apr og okt–dec"). |
| ✏️ **Ændre den sikkert** | Sæt værdier, skift opbygning fra BSim-databasen, vejrfil eller periode, ret skemaer, luk uger (ferie), kopiér eller fjern systemer. Alt sker i en ny fil, som valideres og sammenlignes med originalen. |
| ▶️ **Simulere** | Kører BSimCLI på en kopi i baggrunden med løbende fremdrift og finder selv årsagen, hvis noget går galt (manglende vejrfil, tom resultatliste, NaN-resultater). Kørsler kan stoppes undervejs. |
| 📊 **Forstå resultaterne** | Nøgletal pr. zone, timer over 26/27 °C, energi pr. måned, varighedskurver og typiske døgn, klar til grafer og CSV. |
| 🏗️ **Projektets grundlag** | Læser IFC-modeller (rum, arealer, vinduer pr. orientering, U-værdier og lag) og PDF-plantegninger (sider som billeder, målestok, rumnavne og arealer), og sammenligner BSim-modellen med IFC. |
| ✅ **Tjekke mod branchevejledningen** | Personer, udstyr, belysning, ventilation, sætpunkter, brugstid, placering og vejrfil. Efter kørslen vurderes overtemperatur og CO₂ i brugstiden, med kilde og sidetal. |
| 🎲 **Parametervariation** | Hundredvis af varianter med Sobol-, tilfældig eller fuldfaktoriel sampling, kørt parallelt. Viser følsomhed (Spearman ρ), Pareto-front og et interaktivt parallelkoordinatplot. |
| 🎯 **Målsøgning** | Finder den højeste eller laveste værdi af en parameter, der stadig opfylder dine krav. |
| 📄 **Rapport** | Word-rapport med model, skemaer, tjek, grafer, vurdering og variation. |
| 🧹 **Oprydning** | Overblik over kørsler og frigørelse af plads. Programmet viser altid, hvad der slettes, før det sletter. |

## Hurtig start

**Krav:**
- Windows med BSim installeret (`BSimCLI.exe`, testet med 8.26.12.1)
- [Claude Code](https://claude.com/claude-code)
- [uv](https://docs.astral.sh/uv/)

**Trin:**

1. **Installér uv**, hvis du ikke har det:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

2. **Fortæl pluginnet, hvor BSimCLI ligger.** Åbn derefter terminalen og Claude Code igen.

   ```powershell
   setx BSIM_CLI_PATH "C:\Program Files (x86)\BUILD\BSim\BSim 8.26.12.1\BSimCLI.exe"
   ```

3. **Installér pluginnet** i Claude Code:

   ```text
   /plugin marketplace add KgNDK/BSimMCP
   /plugin install bsim-plugin@bsim-mcp
   ```

4. **Genstart Claude Code** og skriv `Kør bsim_info`. Svaret viser BSimCLI-stien og BSim-versionen.

Første gang henter uv selv Python-afhængighederne. Det tager under et minut.
Du opdaterer med `/plugin marketplace update bsim-mcp` og en genstart.

> [!NOTE]
> Modeller skal være gemt som `.xml`, `.disxml` eller `.bsimxml`. Det gamle `.dis`-format (STEP-tekst) understøttes ikke. Gem det som XML i BSim først.

## Et eksempel

Giv den fulde sti til modellen. Kopier den i Stifinder med Shift + højreklik → *Kopiér som sti*.

> **Tjek C:\Projekter\Kontor.bsimxml mod branchevejledningen. ThermalZone1 er et kontor.**

Claude kører `check_model` og svarer med fund som:
- *"Udstyr 125 W til 4 arbejdspladser; mindst 80 W pr. arbejdsplads"*
- *"Modellens placering passer ikke med vejrfilen. BSim regner solen ud fra placeringen"*

Hvert fund har en kilde og det BSim-felt, der skal rettes.

> **Variér personer 1–11, infiltration 0,05–0,35 og solafskærmning 0,2–0,8 med 80 modeller. Hvad betyder mest for overtemperaturen?**

Claude bygger og validerer varianterne og kører dem parallelt. Svaret er, at antal personer
dominerer (ρ = 0,99), mens infiltration og solafskærmning næsten ingen betydning har inden for de
valgte grænser. Med parallelkoordinatplottet kan du selv filtrere i løsningerne i browseren.

> **Giv betonvæggene en isoleret opbygning fra databasen og vis effekten.**

`search_constructions` finder kandidaterne, og `set_construction` skifter opbygningen i en kopi,
hvor U går fra 2,82 til 0,34 W/m²K. Værdierne er præcis dem, BSimCLI selv regner ud. Derefter
simuleres og sammenlignes de to versioner.

Flere opgaver, du kan prøve:

- "Hvornår kører ventilationen? Luk den i uge 28–31"
- "Skift til vejrfilen Danmark_2013 og simulér kun juni–august"
- "Vis en varighedskurve for den operative temperatur og varmeforbruget pr. måned"
- "Lav en rapport af den sidste kørsel"
- "Hvor meget fylder mine kørsler, og hvad kan ryddes op?"

## Sådan virker det

```mermaid
flowchart LR
    U([Du]) -->|dansk tekst| C[Claude + skills]
    C -->|MCP-værktøjer| S[bsim-plugin<br/>MCP-server]
    S -->|læser| M[(Model<br/>.bsimxml)]
    S -->|skriver kopi| V[(model__v2<br/>.bsimxml)]
    S -->|læser| D[(BSim-database<br/>.disdb)]
    S -->|kører| B[BSimCLI.exe]
    B --> R[(runs/…<br/>resultater)]
    R --> S
```

- **MCP-serveren** (`server/bsim_mcp/`) er skrevet i Python. Al viden om BSim's XML-format,
  database, vejrfiler og BSimCLI ligger i `adapter/`. Den er udledt af BSim's kildekode og
  verificeret med rigtige kørsler, og kilderne står i `docs/`.
- **Skills** (`skills/`) lærer Claude arbejdsgangen og de faglige forbehold, fx at spørge om
  rumtyper før et tjek og at angive kilden til grænseværdier.

### Dine modeller er i sikkerhed

- **Inputmodellen ændres aldrig.** Ændringer skrives til `model__v2.bsimxml`, `__v3` osv.
  Den nye fil valideres, og den afvises, hvis den adskiller sig fra originalen på andet end det
  ønskede.
- **Simuleringer kører på en kopi** i `runs/<model>_<tid>/` ved siden af modellen.
- **Oprydning** sker kun i mapper, pluginnet selv har lavet, og først efter en prøvevisning.

## Værktøjer

38 MCP-værktøjer. Du kalder dem ikke selv, men det er rart at vide, hvad Claude har at arbejde med.

<details>
<summary><b>Læs og forstå modellen</b></summary>

| Værktøj | Formål |
|---|---|
| `bsim_info` | BSimCLI-stien og BSim-versionen (test af forbindelsen) |
| `describe_model` | Periode, options, zoner (areal, volumen, systemer), konstruktioner efter placering, resultatlister |
| `list_zones` | Zoner med rum, nabo-rum og alle systemer |
| `get_element` | Ét objekt med alle felter, slået op på reference (`#9`) eller navn |
| `xpath_query` | Generisk XPath-opslag (maks. 50 resultater) |
| `describe_schedules` | Hvornår systemerne kører, i ord: skemaer, driftstimer pr. år, en uge time for time og delte skemaer |
| `list_constructions` | Opbygningerne med lag fra BSim-databasen, antal brugere og U-værdier |
| `search_constructions` | Søg i databasens opbygninger efter sfb eller navn |
| `search_materials` | Søg i databasens materialer: konstruktion (λ, densitet, cp), ruder (Ug, g, LT) og karme (U) |
| `search_windows` | Vinduestyper i databasen med rudens U, g-værdi, lystransmittans, karm og panel, og det U hver type giver de valgte vinduer |
| `list_weather_files` | Vejrfilerne i installationens Climate-mappe (station, placering, format, dage) |
| `validate_model` | Tjekker, at referencer og feltlister er konsistente |
| `diff_models` | Forskellen mellem to modeller (ændrede felter, tilføjede og fjernede objekter) |

</details>

<details>
<summary><b>IFC og plantegninger</b></summary>

| Værktøj | Formål |
|---|---|
| `read_ifc` | Overblik over en IFC-model: etager, rum (areal, volumen, anvendelse), udvendige vinduer og døre pr. orientering, konstruktioner med U-værdi og lag |
| `ifc_spaces` | Alle rum med kilden til hver værdi (mængdesæt eller geometri) |
| `ifc_element` | Ét IFC-element med materialer og alle egenskaber, slået op på GlobalId, `#id` eller navn |
| `compare_ifc` | BSim-modellen mod IFC: rumareal og volumen samt areal og U-værdi pr. konstruktionstype, med afvigelser over en tolerance |
| `read_drawing` | Plantegninger (PDF, PNG, JPG): siderne som billeder til Claude samt tekst, målestok og rumnavne med areal fra en vektor-PDF. Kan zoome ind på en del |

Revit (`.rvt`) og DWG kan ikke læses direkte. Eksportér IFC fra Revit, og udskriv tegninger som PDF.

</details>

<details>
<summary><b>Ændr modellen (altid i en kopi)</b></summary>

| Værktøj | Formål |
|---|---|
| `set_value` | Ændrer et eller flere felter |
| `set_schedule` | Timer, dage, måneder, uger eller dagsprofil for ét system, eller lukning af uger (ferie). Delte skemaer kopieres først |
| `set_week_schedule` | En hel ugeplan for ét system i ét kald: perioder i rækkefølge med egen tid og dagprofil eller styring (fx hverdage, lørdag, natsænkning, sommernatkøling) og evt. ferielukning. Viser timer pr. år pr. periode og advarer om perioder, der aldrig kører |
| `set_construction` | Ny opbygning til vægge, tage eller gulve. Tykkelse, R og U regnes som i BSim |
| `make_construction` | Laver en ny opbygning af materialer (eksisterende eller nye) og lagtykkelser og skriver den ind i databasen (en kopi ved siden af modellen, eller med `in_place` modellens egen database efter backup). Kan give den til konstruktioner med det samme |
| `build_model` | Tegner en ny model af kasseformede rum ud fra mål: zoner, vægge mod hinanden, adiabatiske sider (vender mod rummets egen zone, eller naborum efter ønske), vinduer og udhæng. Projekt, vejr, database og typer kommer fra en skabelon. Kontrolleret mod BSim's eget Office2 time for time |
| `set_window` | Ny vinduestype (rude + karm) fra databasen til vinduer og døre. Hvert vindues U regnes ud fra dets størrelse som i BSim |
| `make_window` | Laver en ny vinduestype (rude med Ug, g og LT, ψ, karm med U og bredde, evt. panel) og skriver den ind i databasen som `make_construction`. Kan give den til vinduer med det samme |
| `make_material` | Nyt materiale i databasen: konstruktionsmateriale (λ, densitet, cp), rude (Ug, g, LT) eller karm/panel (U) |
| `set_weather` | Ny vejrfil. Placeringen (LOCATION) opdateres som i BSim's GUI |
| `set_period` | Simuleringsperioden (inden for ét år) |
| `add_system` | Tilføjer ethvert BSim-system med valgfri styring: personer, udstyr, lys, infiltration, fugt, varme, køling, udluftning (også naturlig), ventilation (8 styringer), blanding, gulvvarme, varmepumpe og på vinduer solafskærmning og skodder. Laver komponent, kontrol, tid og dele (persontype, ventilatorer m.m.) og fylder BSim 8.26's tomme pladsholdere ud |
| `set_control` | Skifter styringen på et eksisterende system (fx ventilation til CO₂-styret VAV) eller lægger en periode med egen tid og styring foran (natkøling, natsænkning) |
| `copy_object` | Kopierer et system, skema, en kontrol eller komponent, evt. med egne underobjekter |
| `remove_object` | Fjerner et system eller skema inkl. de dele, intet andet bruger |

</details>

<details>
<summary><b>Simulér og læs resultater</b></summary>

| Værktøj | Formål |
|---|---|
| `list_result_variables` | De resultatvariabler, BSim kan skrive, og modellens objekt-id'er |
| `run_simulation` | Simulerer en kopi. Lange kørsler fortsætter i baggrunden |
| `get_simulation_status` | Status for en kørsel (RUNNING, OK eller fejl med årsag) |
| `stop` | Stopper en kørsel, variation eller målsøgning. Det færdige arbejde bevares, og en variation kan fortsættes |
| `summarize_results` | Nøgletal pr. zone: min/maks/middel, timer over 26/27 °C og kWh |
| `results_series` | Serier til grafer: pr. måned, pr. dag, typisk døgn, varighedskurve eller timeværdier |
| `export_results` | Timeværdierne som en ren CSV (til Excel og egne scripts) |
| `make_report` | Word-rapport (.docx) af en kørsel, evt. med en variation |

</details>

<details>
<summary><b>Tjek mod branchevejledningen</b></summary>

| Værktøj | Formål |
|---|---|
| `check_model` | Indstillinger pr. zone mod branchevejledningerne for indeklima (nybyggeri/renovering og skoler) og åbenlyse modelfejl |
| `check_results` | Overtemperatur (TopMean) og CO₂ i brugstiden mod grænserne. Finder også varme, der ikke kan holde sætpunktet |

</details>

<details>
<summary><b>Parametervariation og målsøgning</b></summary>

| Værktøj | Formål |
|---|---|
| `create_variation` | Varianter ud fra fordelinger (interval, værdiliste, normal, tabel, udtryk) med Sobol-, tilfældig eller fuldfaktoriel sampling. Hver variant valideres |
| `run_variation` | Simulerer varianterne parallelt i baggrunden. Kan genoptages, og NaN-kørsler gentages |
| `get_variation_status` | Fremdrift, estimat og fejlede modeller med årsag |
| `variation_results` | Nøgletal pr. model → Excel og Data Explorer-fil, min/median/maks og følsomhed (Spearman ρ) |
| `variation_pcp` | Interaktivt parallelkoordinatplot som én offline HTML-fil: filtre, histogrammer, tabeller og TOM-følsomhed |
| `variation_pareto` | Pareto-front: de modeller, der er bedst i kompromiset mellem to eller flere mål |
| `find_value` / `find_value_status` | Målsøgning: den laveste eller højeste værdi af én parameter, der opfylder kravene |

</details>

<details>
<summary><b>Oprydning</b></summary>

| Værktøj | Formål |
|---|---|
| `list_runs` | Kørsler, variationer og søgninger med status, alder og størrelse |
| `clean_runs` | Rå BSim-logfiler, overflødige genkørsler eller hele mapper. Prøvevisning som standard |

</details>

### Prompts (slash-kommandoer)

Klar-til-brug-opgaver, der vises som slash-kommandoer i Claude Code: skriv `/` og fx `tjek`.
Stier, zonenavne, rumtyper og klasser autoudfyldes.

| Prompt | Gør |
|---|---|
| `simuler` | Beskriver modellen, simulerer den og viser nøgletal pr. zone |
| `tjek` | Tjekker modellen mod branchevejledningen (rumtyper autoudfyldes ud fra modellens zoner) |
| `fejlfind` | Finder fejl og mangler og afslutter med en fast liste (zone, felt, problem), som kan scores automatisk |
| `rapport` | Laver en Word-rapport af en kørsel, evt. med en variation |
| `sammenlign` | Sammenligner to modeller eller to kørsler |
| `variation` | Opretter og kører en parametervariation og viser følsomheden |
| `oprydning` | Viser pladsforbrug og rydder op efter accept |

### Resources

Data, du kan hægte på en besked i Claude Code med `@`:

| Ressource | Indhold |
|---|---|
| `bsim://model/<sti>` | Overblik over en model (som `describe_model`) |
| `bsim://run/<kørselsmappe>` | Status og nøgletal for en kørsel |
| `bsim://guidelines` | Rumtyper, temperaturgrænser og tilladte timer med kilde og sidetal |
| `bsim://variables` | Resultatvariabler med enhed |
| `bsim://weather` | Installationens vejrfiler |
| `bsim://docs/...` | Pluginnets dokumentation (fx `bsim://docs/cli-contract`) |

### Skills

| Skill | Bruges når du … |
|---|---|
| `bsim-modelling` | vil forstå eller ændre en model (beskriv → ændr kopi → simulér → sammenlign) |
| `bsim-tjek` | vil have modellen eller resultaterne vurderet mod branchevejledningen |
| `bsim-resultater` | spørger "hvordan gik det?". Viser nøgletal, overtemperatur, energi og rapport |
| `bsim-grafer` | vil se en graf. Vælger graftypen efter spørgsmålet |
| `bsim-parametervariation` | vil variere parametre. Afløser Excel/AutoIt-værktøjet BSim Parameter Variation |

## FAQ og fejlfinding

<details>
<summary><b><code>bsim_info</code> siger, at BSimCLI ikke er sat op</b></summary>

Sæt `BSIM_CLI_PATH` (trin 2 i hurtig start), og genstart Claude Code helt. Variablen bliver kun
læst, når programmet starter.
</details>

<details>
<summary><b>Værktøjerne mangler i Claude</b></summary>

Kør `/plugin`, og se om `bsim-plugin` er slået til. Tjek også, at `uv --version` virker i en ny
terminal.
</details>

<details>
<summary><b>Kørslen fejler med <code>MODEL_LOAD</code> (exit 30)</b></summary>

Vejr- eller databasefilen findes ikke på den sti, modellen har gemt. Fejlbeskeden viser hvilken.
Læg filen ved siden af modellen, eller brug `set_weather`.
</details>

<details>
<summary><b>Resultatfilen er tom (<code>NO_DATA</code>)</b></summary>

Modellens resultatliste er tom eller fejlstavet. Pluginnet tilføjer selv en standardliste, eller
du kan bede om bestemte variabler.
</details>

<details>
<summary><b>Status <code>NAN_RESULTS</code></b></summary>

BSimCLI slutter af og til uden fejl, men med `nan` i alle værdier (1–4 % af kørslerne). Kør den
igen. Variationer og målsøgninger gør det selv, op til 3 gange.
</details>

<details>
<summary><b>Modellen ligger i OneDrive</b></summary>

Hver kørsel skriver 12–20 MB. Bed Claude bruge en lokal mappe til kørslerne, og ryd op med
`clean_runs`.
</details>

### Kendte begrænsninger

- Kun Windows. BSimCLI findes kun til Windows.
- `.dis` (STEP-tekst) og `.epw` skal først gemmes eller importeres i BSim's GUI.
- Revit (`.rvt`) og DWG læses ikke direkte. Brug IFC og PDF. Geometri tegnes ikke ud fra IFC
  eller tegninger; det sammenligner og hjælper med værdierne. `build_model` kan tegne en ny model
  af kasseformede rum ud fra mål, men ikke skrå eller L-formede rum, og rum, der rører hinanden,
  skal dele hele sider.
- En simulering kan kun dække ét kalenderår, fordi BSimCLI's resultatfil kun dækker det første år.
- BSimCLI skriver tilfældigt `nan`-resultater i 1–4 % af kørslerne. `run_simulation` kører selv
  igen op til to gange.

## Dokumentation

Alt, hvad pluginnet ved om BSim, er dokumenteret med kilde i BSim's kildekode eller i en kørsel:

| Fil | Indhold |
|---|---|
| [`docs/cli-contract.md`](docs/cli-contract.md) | BSimCLI's flag, exitkoder og resultatformat |
| [`docs/xml-structure.md`](docs/xml-structure.md) | Modellens XML-struktur, og hvordan den skrives |
| [`docs/bsim-systems.md`](docs/bsim-systems.md) | Systemfelternes enheder og skemalogik |
| [`docs/constructions.md`](docs/constructions.md) | Opbygninger, databasen og U-værdiberegningen |
| [`docs/weather-period.md`](docs/weather-period.md) | Vejrfilsformatet, placering og simuleringsperiode |
| [`docs/result-variables.md`](docs/result-variables.md) | Resultatvariabler og stavemåde |
| [`docs/parameter-variation.md`](docs/parameter-variation.md) | Parametervariation, målsøgning og Pareto |
| [`docs/reference/`](docs/reference/) | BSimCLI-brugervejledning og branchevejledningernes tal med side og citat |
| [`docs/ifc-drawings.md`](docs/ifc-drawings.md) | IFC og plantegninger: hvad der læses, hvorfra, og sammenligningen med BSim |
| [`docs/evaluation.md`](docs/evaluation.md) | Evaluering: fejlkatalog, fundformat, scoring, harness og sessionslog |
| [`docs/progress.md`](docs/progress.md) | Udviklingslog med fund og verifikationer |

## Udvikling

```powershell
git clone https://github.com/KgNDK/BSimMCP
cd BSimMCP
uv sync
uv run pytest                 # uden BSimCLI: tests mærket @pytest.mark.bsim springes over
$env:BSIM_CLI_PATH = "C:\Program Files (x86)\BUILD\BSim\BSim 8.26.12.1\BSimCLI.exe"
uv run pytest                 # med BSimCLI: også rigtige simuleringer
```

En lokal kopi kan installeres med `/plugin marketplace add C:\sti\til\BSimMCP`.

Sæt `BSIM_MCP_LOG` til en mappe eller en `.jsonl`-fil, så logger serveren hvert værktøjskald med
tid, argumenter, varighed og udfald.

**Opbygning:**
- `server/bsim_mcp/server.py` er et tyndt MCP-lag.
- Logikken ligger i `server/bsim_mcp/adapter/`.
- Skills ligger i `skills/`.
- Evalueringen (fejlkatalog, indsættelse af fejl, scoring og harness) ligger i `eval/` og
  `tools/`. Se [`docs/evaluation.md`](docs/evaluation.md).

**Princip:** gæt aldrig på BSim's format. Læs kildekoden, verificér med BSimCLI og dokumentér det
i `docs/`.

<div align="center">
<sub>Bygget til BSim fra BUILD, Aalborg Universitet. BSim er ikke en del af dette repo.</sub>
</div>
