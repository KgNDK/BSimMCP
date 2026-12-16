---
name: bsim-modelling
description: Arbejd med BSim-bygningsmodeller (.xml, .disxml, .bsimxml) gennem bsim-plugin – læs og beskriv en model, find objekter og værdier, lav ændringer i en kopi, simulér med BSimCLI og sammenlign varianter. Brug når brugeren nævner BSim, en BSim-model, termisk simulering, zoner, konstruktioner, systemer eller vil ændre en parameter og se effekten. Også når brugeren har en IFC-model, Revit-model eller plantegning (PDF) af bygningen, som BSim-modellen skal bygges ud fra eller sammenlignes med.
---

# Modellering med BSim

Pluginnet styrer BSimCLI (8.26.12.1) og læser og skriver modellens STEP-XML. Andre skills:
- `bsim-tjek`: tjek mod branchevejledningerne for indeklima.
- `bsim-resultater`: tabeller med nøgletal.
- `bsim-grafer`: grafer.

## Grundregler

1. **Inputmodellen ændres aldrig.** `set_value` skriver `model__v2.<ext>`, `__v3`, … og
   `run_simulation` simulerer en kopi i `runs/`. Sig til brugeren, hvilken fil der er ny.
2. **Brug den fulde sti.** Er stien forkortet eller kun et filnavn, så spørg efter den. Søg ikke på
   disken, for der ligger ofte flere kopier af samme model.
3. **Gæt ikke på felter.** Slå op med `get_element` eller `xpath_query`, før du ændrer noget, og vis
   den gamle værdi.
4. **Svar kort:** konklusion, nøgletal og filstier. Vis aldrig rå tidsserier.

## Typisk arbejdsgang

| Trin | Værktøj |
|---|---|
| Virker forbindelsen? | `bsim_info` |
| Overblik over modellen | `describe_model(path)` |
| Zoner, rum og systemer | `list_zones(path)` |
| Ét objekt med alle felter | `get_element(path, "#253")` eller `get_element(path, "HeatingCtrl578")` |
| Søgning | `xpath_query(path, "/DIS2/HEATING_CTRL/set_point")` |
| Tjek for fejl | `check_model(path, room_types)` (skill `bsim-tjek`) |
| Ændr i en kopi | `set_value(path, xpath, value)` eller `changes=[...]` |
| Hvornår kører systemerne? | `describe_schedules(path)` eller `describe_schedules(path, system)` |
| Ændr brugstid, profil eller ferie for ét system | `set_schedule(path, system, hours=…, days=…, profile=…, close_weeks=…)` |
| Giv et system en hel ugeplan | `set_week_schedule(path, system, periods=[…], close_weeks=…)` |
| Anden opbygning (U-værdi) | `search_constructions(path, "21.10")`, `set_construction(path, "21.10.12", from_element="21.10.04")` |
| Ny opbygning af materialer | `search_materials(path, "wool")`, `make_construction(path, "Ydervæg 250", layers=[{"material": "m11", "thickness": 0.25}, …], from_element="21.10.12")` |
| Anden vinduestype (U, g, LT) | `search_windows(path, "31.01", windows=["WinS"])`, `set_window(path, "31.01.13", from_type="Door with glazing")` |
| Vejrfil | `list_weather_files()`, `set_weather(path, "Danmark_2013.dry")` |
| Periode | `set_period(path, "2011-01-01", "2011-12-31")` |
| Zonen mangler et system (personer, udstyr, lys, infiltration, varme, køling, udluftning, ventilation) | `add_system(path, zone, kind, values)` |
| Ekstra system eller skema | `copy_object(path, id, changes, attach_to, deep)` |
| Fjern et system eller skema | `remove_object(path, id)` |
| Hvad blev ændret? | `diff_models(original, kopi)` |
| Simulér | `run_simulation(path)`. Kører den længe, så brug `get_simulation_status(run_dir)` |
| Nøgletal | `summarize_results(run_dir)` |
| Graf eller CSV | `results_series`, `export_results` |
| IFC-model af bygningen | `read_ifc(ifc)`, `ifc_spaces`, `ifc_element`, `compare_ifc(path, ifc, mapping)` |
| Plantegning (PDF/billede) | `read_drawing(pdf, pages="1", region=[x0, y0, x1, y1])` |

**Grundlag fra projektet (IFC og plantegninger):**
- `read_ifc(ifc)` giver overblik: etager, rum med areal og volumen, vinduer pr. orientering og konstruktioner med U-værdi og lag. Detaljer findes med `ifc_spaces` og `ifc_element`.
- `compare_ifc(model, ifc, mapping)` viser, hvor BSim-modellen afviger fra IFC: rumareal, volumen, areal og U-værdi pr. konstruktionstype. Par rummene med `mapping`, når navnene ikke er ens.
- `read_drawing(pdf)` sender siderne som billeder og giver fra en vektor-PDF også tekst, målestok og rumnavne med areal. Brug `region` til at zoome ind på en del af tegningen.
- Brug rummenes anvendelse (IFC `usage`/`long_name` eller tegningens rumnavne) til at *foreslå* rumtyper til `check_model`. Bed brugeren bekræfte dem.
- Revit (`.rvt`) og DWG kan ikke læses. Bed om en IFC-eksport eller en PDF.
- Tal fra IFC og fra tegningens tekst er projektets egne. Mål aflæst på et billede er kun et groft tjek.
- Pluginnet tegner ikke geometri ud fra IFC eller tegninger. Afviger rum eller vinduer meget, skal det rettes i BSim's GUI. En ny model af kasseformede rum kan tegnes med `build_model` (se nedenfor). Systemer, skemaer, opbygninger og værdier kan rettes her.

**Sammenligning af varianter:**
1. Ændr kopien.
2. Simulér både original og kopi.
3. Kør `summarize_results` på begge.
4. Vis én tabel med Δ. Skriv altid, hvad der blev ændret (felt, gammel → ny værdi).

## Modellens opbygning (det vigtigste)

- **Rodelementet er `<DIS2>`.** Alle objekter ligger fladt under det. Objekter har `rid="#n"`
  (unik nøgle) og et `<id>`-navn, som **ikke** er unikt. Referencer skrives `#n`, lister er adskilt
  af mellemrum, `$` betyder ingen, og enums skrives `.X.`.
- **Zoner er `THERMAL_ZONE`.** Zonens rum står **kun** i `composed_of`.
  - Rum med `behave_like` er nabo-rum (virtuelle zoner) og hører ikke til zonen.
  - Gulvareal og nettovolumen regnes ud fra rummets indre skal (`describe_model` viser dem).
- **`u_value` beregnes af BSim** ud fra konstruktionens opbygning i databasen og kan ikke sættes.
  Skal U-værdien ændres, skal opbygningen ændres i BSim's database.
- **Systemer** (`SYSTEM` → én komponent + en ordnet liste af `SCHEDULE`) er detaljeret i
  `docs/bsim-systems.md`:
  - **Alle laster er absolutte pr. zone.** `PEOPLE_LOAD/number_of_people` er et antal personer, og
    `EQUIPMENT/heat_load` og `LIGHTING/task`, `general` er kW for hele zonen. Kun `HEATING`/`COOLING`
    kan være W/m² (`unit = 1`).
  - Den første `SCHEDULE`, hvis `TIME_DEFINITION` passer, bestemmer timen. Passer ingen, er
    systemet slukket. En `TIME_DEFINITION` uden måned og uge er aldrig aktiv.
  - `DAY_PROFILE` har procent pr. time. Time n er timen, der slutter kl. n.
  - `SYSTEM/active = 0` betyder, at systemet slet ikke simuleres.
- **Periode:** `DIS_PROJECT/start_time` og `end_time` (fx `2011.1.1`–`2011.12.31`). `options` er en
  bitmaske, som `describe_model` afkoder.
- **CO₂ ude:** `SITE/co2`. Modeller fra BSim 7.16 har 350 ppm, mens nye har 400 ppm. Værdien følger
  med, når en gammel model gemmes i en ny version.
- **Vejrfil:** `SITE/weather_file`. BSimCLI leder først efter den gemte sti og derefter i
  `<BSim>\Climate\`.

## Ændringer med `set_value`

- XPath skal ramme **feltelementer**, fx:
  - `/DIS2/HEATING_CTRL[id='HeatingCtrl578']/set_point`
  - `/DIS2/SITE/co2`
  - `/DIS2/SYSTEM[id='Venting']/active`

  Rammer XPath'en flere elementer, ændres alle. Brug `[id='...']` for at ramme ét.
- Tal skrives med decimalpunktum (`21.5`). En enum skal være en værdi, der allerede bruges i
  modellen. Referencer skal findes.
- Flere ændringer i én fil: `changes=[{"xpath": ..., "value": ...}, ...]`.
- Afvises: `u_value` og `id`. Nye zoner, rum, geometri og konstruktioner laves i BSim.

## Skemaer

- `describe_schedules` viser hvert systems skemaer i ord, driftstimer pr. år og hvilke andre
  systemer der deler samme skemaobjekter. Med `system` vises også en uge time for time. Nævn
  noterne i `when` for brugeren (fx "aldrig aktiv" og "uge 1-53 gør den aktiv hele året").
- BSim's tal: time n er (n-1):00–n:00, så **kl. 8–17 skrives `9-17`**. Dag 1 er mandag. Uger er
  BSim's egne uger, og svaret viser datoerne.
- `set_schedule` ændrer kun det valgte system. Deler det skemaobjekt med andre, kopieres
  objektet først (`copied` i svaret). Fortæl brugeren driftstimerne før og efter.
- Ferie eller lukning: `close_weeks="28-31"` tager ugerne ud af systemets tidsdefinitioner, så
  systemet er slukket i dem. Det virker for alle systemtyper.
  - En definition i delvise måneder, der overlapper ugerne, kan ikke udtrykkes. Så skal
    måneder eller uger ændres direkte.
  - En profil med 0 % hele døgnet afvises, fordi BSim ikke kan simulere den.
- **Ugeplan:** `set_week_schedule` erstatter alle systemets perioder med en ny liste.
  - BSim bruger den første periode, der passer. Undtagelser (lørdag, nat, sommer) skal derfor
    stå før hovedreglen.
  - En periode uden tid gælder resten af tiden, og timer, som ingen periode dækker, er slukket.
  - Hver periode har `hours`/`days`/`months`/`weeks` og enten en `profile` (personer, udstyr,
    infiltration, fugt, varmepumpe) eller `values`/`control`, fx natsænkning:
    `[{"hours": "1-6 23-24", "values": {"set_point": 17}}, {"values": {"set_point": 21}}]`.
  - Uden `values` beholdes systemets nuværende styring.
  - Svaret viser timer pr. år for hver periode. Nævn det for brugeren, hvis en periode aldrig
    kører.

## Stop en kørsel

`stop(mappe)` stopper en simulering, variation eller målsøgning, som denne server har startet.
Mappen er `run_dir`, variationsmappen eller søgemappen. Afbryder brugeren et kald, der venter på
en kørsel, stoppes kørslen også.

## Oprydning

Kørsler og især variationer fylder (en variation med 80 modeller og genkørsler kan fylde
flere hundrede MB). `list_runs(mappe)` viser, hvad der ligger. `clean_runs(mappe, what=...)` kører
altid først som prøve (`dry_run=true`): vis brugeren antal og MB, og slet kun (`dry_run=false`)
efter et klart ja. Kan klienten spørge brugeren direkte, viser `clean_runs` selv listen og spørger,
før den sletter. Et nej sletter intet (svaret har da `deleted: 0`).

- `raw`: BSim's binære logfiler (.g97/.s97). Pluginets værktøjer bruger dem ikke, men BSim's GUI
  skal bruge dem for at vise resultaterne.
- `stale`: gamle genkørsler i variationer og søgninger, som ikke længere bruges.
- `all`: hele kørsels-, variations- og søgemapper. Brug `older_than_days`.

Kørende og netop ændrede mapper springes over. Inputmodeller ligger aldrig i de mapper.

## Konstruktioner

- `u_value` kan ikke sættes direkte. Den følger opbygningen, som BSimCLI henter fra databasen efter
  sfb-koden. Skift opbygning med `set_construction`. Find kandidater med `search_constructions`
  og sammenlign R (U ≈ 1 / (R + 0,17) for en ydervæg).
- Findes opbygningen ikke, så lav den: `search_materials` finder materialerne, og
  `make_construction` skriver opbygningen (lag yderst først, tykkelser i m) ind i en kopi af
  databasen ved siden af den nye model. Modellen peges på kopien. Den oprindelige database ændres
  kun med `in_place=true` (efter backup). Spørg brugeren før `in_place`, fordi andre modeller deler
  databasen. Lag i selve modellen virker ikke, for BSimCLI sletter dem før kørsel.
- `list_constructions` viser lagene. Står der en note om, at databasen afviger, bruger BSimCLI
  databasens værdier ved kørsel.
- Vinduer og døre: `search_windows` viser hver vinduestypes rude (Ug, g, LT, ψ), karm og panel
  og, med `windows=[...]`, det U typen giver netop de vinduer. `set_window` skifter typen i en
  kopi (`from_type` = alle vinduer med en type, eller `windows`). Bemærk karmen: en type uden
  karm (bredde 0) gør hele hullet til glas og giver mere sol ind. Typer med `problems` er
  ufuldstændige i databasen og afvises. Rudedata i gamle Access 97-filer som SBIDATA læses med
  Windows' 32-bit Jet-driver.
- Findes vinduestypen ikke (fx en rude fra et produktblad med Ug, g og LT), så lav den med
  `make_window`: rude (`glazing`), ψ (`psi`), karm (`frame`, `frame_width` i m) og for døre panel
  (`panel`, `panel_percent`). Hver af dem kan være et materiale fra `search_materials(kind=…)` eller
  nye værdier. Den skrives i databasen som `make_construction`. `make_material` laver et enkelt nyt
  materiale (konstruktion, rude eller karm). Husk panelet, når en dør eller et vindue erstattes:
  31.01.10 i SBIDATA har 50 % træpanel, og uden det kommer dobbelt så meget sol ind.

## Vejrfil og periode

- `set_weather` opdaterer også modellens placering (LOCATION) fra vejrfilen, som BSim's GUI gør.
  Solen regnes ud fra placeringen. Brug kun `update_location=false`, hvis brugeren bevidst vil
  beholde en anden placering.
- `.epw` skal først importeres i BSim's GUI. BSimCLI læser kun `.dry`/`.try`.
- `set_period` tager kun perioder inden for ét år, fordi BSimCLI's resultatfil kun dækker det
  første kalenderår. En fyringssæson over nytår skal deles i to kørsler, eller hele året skal
  simuleres.
- Skifter året, flytter ugedage og BSim-uger, og dermed skemaerne.

## Tilføj et system

- `add_system` laver et helt system i en zone: komponent, kontrol, tidsdefinition og for
  personer også persontypen. Intet skal oprettes i BSim først. Sig aldrig til brugeren, at et
  system eller en persontype skal laves i BSim.
- En ny model fra BSim 8.26 har alle systemer som tomme, inaktive pladsholdere
  (`has_component = $`). `add_system` fylder pladsholderen ud og slår den til.
- Hovedværdien skal med i `values`, og den skal komme fra brugeren eller vejledningen.
  Gæt den ikke:
  - personer: `number_of_people` (antal i zonen)
  - udstyr: `heat_load` (kW for hele zonen)
  - lys: `general` (kW for hele zonen)
  - infiltration og udluftning: `basic_air_change` (h⁻¹)
  - varme: `max_power` (kW)
  - køling: `max_power` (kW, negativ)
  - ventilation: `supply` (m³/s). RAC-styring kræver også `min_supply_ratio`.
  - fugt: `load` (kg/h)
  - blanding: `air_flow` (m³/s) og `air_source` (en anden zone)
  - gulvvarme: `destination` (konstruktion i zonen) og `layer`. Konstruktionen skal have
    mindst 2 lag.
  - varmepumpe: `nom_eff` og `nom_cop`. Systemet efterberegner varmepumpens varme og el ud fra
    zonens varmebehov og laver selv projektets DESIGN_PARM.
  - varme og køling skal også have `set_point` (°C)
- Alle BSim-systemer kan laves. Alle de styringer, simuleringen accepterer, vælges med
  `control`:

  | System | Styringer |
  |---|---|
  | lys | `light`, `daylight` (kræver dagslysfaktorer `sf1` på zonens vinduer) |
  | varme | `thermostat`, `floor` (varme i et lag af en konstruktion eller fra overfladen) |
  | køling | `thermostat`, `fan_coil` |
  | ventilation | `zone_temp`, `inlet`, `vav`, `vav2`, `moisture`, `night_cool`, `rac`, `nvvk` |
  | solafskærmning | `shading`, `sensor`, `blind`, `glare` (blind/glare kræver referencepunkter fra BSim's dagslysberegning) |

  Fejlbeskeden ved en forkert styring viser mulighederne med forklaring.
- Felter på delobjekter gives som `"rolle/felt"`, fx `"has_output_fan/pressure_rise"` eller
  `"cool_data/set_point"`. Et forkert felt giver en liste over de gyldige.
- **Vinduessystemer** (`shading`, `shutter`) sættes på et vindue, fx `zone="S2"`. Med en zone
  som `zone` sættes systemet på alle zonens udvendige vinduer. Simuleringen bruger dem kun på
  vinduet.
- **Vinduesåbning** findes ikke som eget system i simuleringen. Brug `venting` med `natvent`
  1-5, og sæt vinduernes åbningsandel `a_frac` med `set_value`.
- **Skift styring på et eksisterende system** med `set_control`, fx ventilation til
  CO₂-styret VAV. Med `new_schedule=true` og en tid lægges en periode foran de andre, fx
  natkøling eller natsænkning.
- Brugstid er som standard man–fre 8–17 (`hours="9-17"`, `days="1-5"`). Varme, køling og
  infiltration kører hele året, og natkøling kører kl. 22-07. Sæt rumtypens brugstid med
  `hours`/`days` og evt. en dagprofil med `profile`.
- Har zonen allerede et personsystem uden persontype (`people_type = $`), giver
  `add_system(kind="people")` det en persontype og ændrer ikke resten.
- Svaret viser alle felter og standardværdier (`defaults_used`). Vis dem for brugeren.

## Kopiér og fjern objekter

- `copy_object` kopierer et system, skema, en tidsdefinition, profil, kontrol eller komponent.
  - Kopien deler som udgangspunkt komponent og skemaer med originalen. Skal kopien have sin
    egen effekt eller tid, så brug `deep`, fx `deep=["has_component", "has_schedule"]`.
    Ret derefter kopiens felter med `set_value` (brug det nye `#n`).
  - Et nyt system sættes på en zone med
    `attach_to=[{"object": "ThermalZone246", "field": "has_service"}]`.
  - Et ekstra skema sættes på et system med `{"object": "#301", "field": "has_schedule"}`.
    BSim bruger det **første** skema, der matcher timen. Et skema, der lægges sidst, gælder
    derfor kun i de timer, hvor de andre ikke matcher.
- `remove_object` fjerner fx et system fra en zone. Systemets egne skemaer, kontroller og
  komponent forsvinder med, mens delte objekter bevares.
  - Vil brugeren kun slå systemet fra midlertidigt, så sæt hellere `active` til 0 med
    `set_value`.
- Navne er ikke altid unikke (fx to `SolarShading`). Brug så referencen `#n`.

## Resultater

- Resultatlisten (`PARAMS`) bestemmer, hvad BSimCLI skriver. Er listen tom, tilføjer pluginnet en
  standardliste i kørselskopien:
  - Top, TopMean, Co2, qHeating, qVenting, qSunRad, qPeople og qLighting pr. zone
  - samt ExtTmp
- Egne variabler: `run_simulation(path, variables=["TopMean", "SurfTmp1(Construction6)"])`. Navne
  finder du med `list_result_variables`.
  - Stavemåden skal være nøjagtig (`TzFloor`, ikke `Tzfloor`).
  - Vejrobjektet hedder `[Outdoor]`.
- Relevante nøgletal:
  - timer over 26 °C og 27 °C (`summarize_results`, alle timer)
  - de samme timer i brugstiden på TopMean (`check_results`)
  - varmeforbrug i kWh og kWh/m²
  - min/maks-temperatur
- `summarize_results` tæller over **alle** timer. Vejledningernes krav gælder brugstiden. Brug
  `check_results` til den vurdering.

## Faldgruber

- **`.dis`-filer** (STEP-tekst) understøttes ikke. Bed brugeren gemme som .xml, .disxml eller
  .bsimxml i BSim.
- **Database:** BSimCLI finder databasen ud fra den gemte sti eller i modellens mappe. Pluginnet
  sender stien med, når en kopi køres fra en anden mappe.
- **OneDrive:** `runs/` ved siden af modellen fylder 12–20 MB pr. kørsel (`.g97`). Brug
  `runs_dir` til en lokal mappe, hvis modellen ligger i OneDrive.
- **Mistænkelige værdier:** Undersøg modellen, før du konkluderer. Det kan fx være en opvarmet zone
  med minimumstemperatur under 0 °C, CO₂ konstant ved udeniveau eller 0 kWh varme.
  - Er systemet aktivt?
  - Matcher skemaet?
  - Er der en persontype (`people_type`)?
  - Peger ventilationen på en FAN?

  `check_model` finder de fleste af disse fejl.

## Ny model af kasseformede rum (`build_model`)

Når der ikke findes en BSim-tegning, IFC eller plantegning, kan modellen tegnes ud fra mål:

- `build_model(template, output_path, rooms, windows, constructions)`. Skabelonen er en eksisterende
  BSim-model: projekt, sted, vejrfil, database, standarder og typer genbruges; rum, geometri og
  systemer gør ikke. Skabelonen ændres ikke.
- Akser: x mod øst, y mod nord, z op. `width` langs x, `depth` langs y. Mål er til væggenes midte,
  som BSim tegner. Svaret viser `net_size`, `net_floor_area` og `net_volume`, som BSim regner dem
  (hele vægtykkelsen mod det fri, halvdelen mod et naborum). Er rummets mål givet indvendigt, så
  gør rummet større med forskellen, og byg igen.
- Rum, der rører hinanden, skal dele hele sider. Siden bliver indervæg eller etageadskillelse.
  Delvis berøring afvises: del rummet i to.
- `adiabatic: ["north", "floor", ...]` er til sider inde i bygningen, mod rum der ikke modelleres.
  Siden vender mod rummets egen zone (finish "Facing" = zonen, som i BSim's GUI), så den ikke taber
  varme og ikke bliver en ekstra bygning. Den får typen `internal_wall` eller `internal_floor`.
  `adiabatic_as="neighbour"` giver i stedet et naborum bag siden, der følger zonens temperatur (som
  BSim's Office2). Begge giver samme resultat. Øvrige frie sider vender mod det fri: ydervæg, tag
  og gulv mod udeluft. Vinduer kan ikke sidde i en adiabatisk side.
- Vinduer: `{"room", "wall", "width", "height", "sill", "count"}` fordeles jævnt, eller med
  `offset` fra væggens venstre ende set udefra. `type` (sfb, se `search_windows`) og
  `overhang: {"depth", "distance"}` kan gives.
- `constructions`: rolle → sfb for `external_wall`, `internal_wall`, `roof`, `ground_floor`,
  `internal_floor` og `window`. Ikke givne roller tager skabelonens standarder.
- Bagefter: systemer med `add_system`, så `check_model` og simulering.
