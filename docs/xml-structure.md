# BSim-modellens XML-struktur (STEP-XML, `.xml`/`.disxml`/`.bsimxml`)

BSim kan gemme modeller som `.xml`, `.disxml` eller `.bsimxml`. Indholdet er det samme STEP-XML i alle tre tilfælde, og pluginnet ser ikke på endelsen. Det gamle STEP-tekstformat `.dis` understøttes ikke og giver en fejlbesked om at gemme som XML.

Status: godkendt ved CHECKPOINT 1 (2026-12-09). Kilde: analyse af `examples/Office2.disxml` og `examples/Testroom.disxml`. Begge er skrevet af BSim 7.23. Der ligger intet XSD-skema i repoet. Bitbetydningerne i `options` kommer fra `DISMDL/DIS2.h` og filformatmarkøren fra `Step/FileVersion.h` i BSim-repoet, som kun blev læst.

## Overordnet form

```xml
<?xml version="1.0" encoding="ISO-8859-1" ?>
<!-- FILE_DESCRIPTION(('DIS2 model', 'STEP.DLL version 7, 7, 10, 29','SBI','BSim, Version 7.23.5.31(BS7121-255)')); -->
<!-- FILE_NAME('C:\...\Testroom.disxml','23.07.2026 10.53'); -->
<DIS2>
	<BUILDING rid="#1"><id>Building1</id>...<has_thermal_zones>#5 #6</has_thermal_zones></BUILDING>
	<CELL rid="#7"><id>Cell2</id><volume>-56</volume><bounded_by>#8 #9 #10 #11 #12 #13</bounded_by></CELL>
	...
</DIS2>
```

- **Encoding ISO-8859-1**, og den skal bevares ved skrivning. `°` i `PARAMS/param` er et Latin-1-tegn.
- To kommentarer før roden (`FILE_DESCRIPTION`, `FILE_NAME`). De bør bevares.
- Rod: `<DIS2>`. Filer gemt af BSim 8.26 og senere har `format="1" version="8.26.x.y"` på roden. BSimCLI afviser filer med et højere `format` end det, den kan læse, og en ødelagt markør. Eksemplerne har ingen markør, og det er tilladt.
- **Fladt**: Alle objekter er direkte børn af `<DIS2>`, og der er ingen indlejring. Hvert objekt er ét element på én linje, adskilt med tab.
- Hvert objekt har attributten **`rid="#<n>"`**, et unikt referencenummer i filen, og ét barn pr. felt. Første felt er altid `<id>`.

## Feltværdier

| Værdi | Betydning | Eksempel |
|---|---|---|
| `#12` | reference til objektet med `rid="#12"` | `<located_on_site>#4</located_on_site>` |
| `#8 #9 #10` | liste af referencer, adskilt med mellemrum | `<bounded_by>#8 #9 …</bounded_by>` |
| `$` | null (ingen værdi eller reference) | `<made_of>$</made_of>` |
| tomt element | tom liste eller tom streng | `<includes_segments></includes_segments>` |
| `.NAVN.` | enum | `.HEATED.`, `.HEAT_SYS.` |
| `.T.` / `.F.` | boolean | `<central>.F.</central>` |
| `'tekst'` | STEP-streng med apostroffer, kun nogle steder | `<description>''</description>` |
| tal | punktum som decimaltegn, ingen fast præcision | `5.70652`, `0.0952381`, `-56` |

## Identitet: `rid` vs `id`

- **`rid` er den eneste unikke nøgle.** Alle referencer går til `rid`. Der var ingen ubrugte referencer i eksemplerne.
- **`<id>` er et navn og er ikke unikt.** I Office2 har to `SYSTEM` id'et `SolarShading`, flere `CONSTRUCTION_ELEMENT` deler id (fx `21.10.04 - Concrete 200` to gange), og alle `SCHEDULE` har tomt `<id>`.
- Navnet i `<id>` bruges i resultatfilens kolonner, fx `Top(ThermalZone246)°C` og `qFaceBal(Construction6)kW`.
- Derfor bør `get_element` slå op på `rid` og kun tillade `id`, når det er entydigt.

## Felter, der optræder to gange

`CONSTRUCTION` og `WINDOOR` har **`u_value` to gange** med samme værdi. Den ene er fra baseklassen, den anden fra underklassen. XPath skal bruge `u_value[1]` for at få én værdi.

**`u_value` beregnes og kan ikke sættes** (bekræftet). Den regnes ud fra konstruktionens opbygning i databasen ved import. Derfor skal `set_value` afvise `u_value`. En anden U-værdi kræver en anden opbygning i databasen, eller at `of_type` peger på en anden `CONSTRUCTION_ELEMENT`.

## Objekttyper og referencer

Antal i (Testroom / Office2). Pilene viser referencefelter.

### Bygning og zoner
| Type | Antal | Felter (udvalg) | Referencer |
|---|---|---|---|
| `BUILDING` | 1 / 1 | `rotation`, `height` | `composed_of`→ROOM*, `has_thermal_zones`→THERMAL_ZONE*, `located_on_site`→SITE |
| `THERMAL_ZONE` | 2 / 1 | `solar_to_*`, `kappa`, `top_height`, `top_frac` | `composed_of`→ROOM*, `has_service`→SYSTEM* |
| `ROOM` | 2 / 6 | `ref_x/y/z`, `has_type` (`.HEATED.`, `.UNKNOWN_TYPE.`) | `represented_by_cell`→CELL, `has_inner_shell`→CELL, `behave_like`→THERMAL_ZONE |
| `CELL` | 4 / 12 | `volume` (kan være negativ, se spørgsmål) | `bounded_by`→FACE_SIDE* |

**Zoner = `THERMAL_ZONE`** (bekræftet af Mikkel). Rum (`ROOM`) og celler er geometri og ikke zoner. Det er kun termiske zoner, der optræder i simulering og resultater, fx `Top(ThermalZone246)`.

**En zones rum er kun dem i `THERMAL_ZONE/composed_of`.** `ROOM/behave_like` gør *ikke* et rum til en del af zonen. Det gør rummet til en **virtuel zone** (TSBI5 `SimVirtualZone`): et nabo-rum, hvis temperatur følger zonen og fungerer som randbetingelse. Det alternative felt er `has_temp`, der peger på en fast rumtemperatur. I Office2 er zonen altså kun `OfficeCell` (19,6 m²), og de 5 rum omkring er nabo-rum. (Rettet 2026-12-09 ved CHECKPOINT 2. Fase 1 antog fejlagtigt foreningsmængden.)

**Konstruktionens placering** står ikke i noget felt (`exposure` er 0 i alle eksempler). Den udledes af rummene på fladens to sider (`FACE/has_face_side` → `FACE_SIDE/faces_cell`):
- én side uden rum (`$`) er klimaskærmen: lodret = ydervæg, vandret i rummets bund = gulv (mod det fri/jord), vandret i toppen = tag
- to zoner = mellem zoner. Samme zone = inden for zonen. Et nabo-rum uden zone = mod nabo-rum.
- Klimaskærm, der kun hører til et nabo-rum, markeres for sig. Den afgrænser ikke zonen.

**U-værdien** gemmes af BSim (`DISMDL/ENCL.cpp` `Construction::CalcUValue`):
- Konstruktion: `U = 1 / (R_element + Σ R for finish)`. Overgangsmodstandene ligger i `FINISH/r` på hver side. Testroom har `r = 0.04` på begge sider og uisoleret beton, deraf U ≈ 5,0–5,7.
- Vindue/dør: `U = (A_glas·U_g + l_g·ψ_g + A_r·U_r + A_f·U_f) / A_total` ud fra databasens data.
- Uden `of_type`: standardværdien `1.0`.

**Volumen:** Et rum har en ydre skal (`represented_by_cell`, negativ `volume`) og en indre skal (`has_inner_shell`, positiv `volume`). **Nettovolumen er den indre skals `volume`** (bekræftet).

**Gulvareal** står ikke i et felt. Det udledes af geometrien (bekræftet): de vandrette flader i rummets indre skal, hvor normalen peger nedad, summeres via `FACE/area`. Den præcise metode fastlægges og testes i fase 3/4.

### Geometri
| Type | Felter | Referencer |
|---|---|---|
| `FACE` | `area`, `round` | `has_edge`→EDGE*, `has_face_side`→FACE_SIDE* |
| `FACE_SIDE` | `locked` | `has_face`→FACE, `faces_cell`→CELL, `has_normal`→VECTOR3D |
| `EDGE` | `edge_length` | `has_vertex`→VERTEX* |
| `VERTEX` | – | `has_geometry`→VECTOR3D |
| `VECTOR3D` | `x`, `y`, `z` | – |

### Konstruktioner og materialer
| Type | Felter (udvalg) | Referencer |
|---|---|---|
| `CONSTRUCTION` | `u_value` (×2), `thickness`, `exposure` | `represented_by`→FACE, `of_type`→CONSTRUCTION_ELEMENT, `has_finish`→FINISH*, `includes_segments`→WINDOOR* |
| `WINDOOR` (vindue/dør) | som CONSTRUCTION + `frame_area`, `panel_area`, `sf1..3`, … | `of_type`→COMPLETION_ELEMENT, `overhang`→RELATIVE_POSITION, `has_service`→SYSTEM (solafskærmning) |
| `CONSTRUCTION_ELEMENT` | `name`, `sfb`, `thickness`, `resistance` | `composed_of` (tom i eksemplerne, lag hentes fra databasen) |
| `COMPLETION_ELEMENT` | som ovenfor | |
| `FINISH` | `r`, `z`, `rc`, `filtration` | `represented_by`→FACE_SIDE, `made_of`, `facing` |
| `DEFAULTS` | standardkonstruktioner | →CONSTRUCTION_ELEMENT / COMPLETION_ELEMENT |

Lagopbygningen (materialer, tykkelser) ligger **ikke** i XML'en. Den hentes fra databasen (`.disdb`) ved simulering, og BSimCLI-loggen viser den resulterende lagopdeling. Se `docs/constructions.md`.

### Systemer og styring (kun Office2)
| Type | Felter (udvalg) | Referencer |
|---|---|---|
| `SYSTEM` | `active` (0/1), `system_type` (`.HEAT_SYS.`, `.LIGHT_SYS.`, `.PEOP_SYS.`, `.VENTING_SYS.`, `.VENTILATION_SYS.`, `.SHADING_SYS.`) | `has_component`→komponent, `has_schedule`→SCHEDULE* |
| `SCHEDULE` | – (`id` tomt) | `has_control`→styring, `has_time_definition`→TIME_DEFINITION |
| `TIME_DEFINITION` | `hour` (`9-17`), `day` (`1-5`), `week`, `month` (`1-4 10-12`) | |
| Komponenter | `HEATING` (`max_power`, …), `LIGHTING`, `PEOPLE_LOAD` (`number_of_people`), `VENTING` (`basic_air_change`, …), `VENTILATION`, `SHADING`, `FAN`, `RECOVERING_UNIT` | |
| Styringer | `HEATING_CTRL` (`set_point`, `design_temp`), `LIGHT_CTRL`, `VENTING_CTRL`, `SHADING_CTRL`, `ZONE_TEMP_CTRL`, `DAY_PROFILE` | |

### Projekt, sted og output
| Type | Felter |
|---|---|
| `DIS_PROJECT` | `database` (sti til `.disdb`), `tstep` (tidsskridt pr. time), `options` (bitmaske), `layer_thick`, `start_time`/`end_time` (`ÅÅÅÅ.M.D`) |
| `SITE` | `weather_file` (sti til `.dry`), `refl_rad`, `co2` → `has_location`→LOCATION |
| `LOCATION` | `latitude`, `longitude`, `time_zone`, `elevation` |
| `PARAM_LIST` → `PARAMS` | `name`, `param` = outputvariabler som `'Top(ThermalZone183)°C';'qSunIn(…)kW';…` |

### `DIS_PROJECT/options`-bits (fra `DIS2.h`)
| Bit | Betydning |
|---|---|
| 1 | Optimized |
| 2 | Xsun (detaljeret solfordeling) |
| 4 | Moisture (fugt) |
| 8 | Langbølget himmelstråling |
| 16 | Langbølget stråling |
| 32 | Latent varme |
| 0 / 64 / 128 / 192 | Solmodel: Petersen / Muneer / Lund / Perez (bit 6–8) |
| 512 | Glazing Temp |
| 1024 | NatVent (BSim sætter den altid) |
| 2048 | Kuldebroer |
| 4096 | Auto FaceSide |
| 8192 | MZM (kræver BSimNv) |
| 16384 | Regts |

Eksempler: Testroom `5633` = 1+512+1024+4096. Office2 `5635` = det samme + Xsun.

## Eksempler på XPath (verificeret med lxml)

| Formål | XPath | Office2 |
|---|---|---|
| Alle zone-navne | `/DIS2/THERMAL_ZONE/id/text()` | `ThermalZone246` |
| Objekt ud fra rid | `/DIS2/*[@rid='#9']` | THERMAL_ZONE |
| Rum, der peger på en zone | `/DIS2/ROOM[behave_like='#9']/id/text()` | 6 rum |
| Rum i zonens `composed_of` | `/DIS2/THERMAL_ZONE[id='ThermalZone246']/composed_of/text()` | `#2` |
| Aktive systemtyper | `/DIS2/SYSTEM[active='1']/system_type/text()` | 5 typer |
| Varmesetpunkter | `/DIS2/HEATING_CTRL/set_point/text()` | `20, 20, 15` |
| Options-maske | `/DIS2/DIS_PROJECT/options/text()` | `5635` |
| Vejrfil | `/DIS2/SITE/weather_file/text()` | BSim10-sti |
| Vindues-U-værdier | `/DIS2/WINDOOR/u_value[1]/text()` | 20 værdier |

Referencer opløses i to trin: Læs `#n` i feltet, og slå derefter `/DIS2/*[@rid='#n']` op. Til lister skal teksten splittes på mellemrum.

## Afklaret ved CHECKPOINT 1

1. Zoner er kun `THERMAL_ZONE`.
2. Gulvareal udledes af geometrien.
3. `CELL/volume`: Der er en ydre skal (negativ) og en indre skal. Den indre er nettovolumen.
4. `u_value` beregnes ud fra opbygningen i databasen og kan ikke sættes.
5. Resultaterne er `--results`-tekstfilen (TSV). Hvilke variabler der skrives, styres af en resultatliste (`PARAMS`). Pluginnet kan selv sætte en ind i en kopi af modellen og vælge den med `--params`.

## Resultatliste (`PARAMS`) – format

```xml
<PARAM_LIST rid="#213"><id>…</id><has_params>#214</has_params></PARAM_LIST>
<PARAMS rid="#214"><id>Param350</id><name>Param350</name><param>'Top(ThermalZone183)°C';'qSunIn(ThermalZone183)kW';…</param></PARAMS>
```

- `has_params` er en liste. Flere resultatlister kan ligge i samme model.
- `param` er variabler i apostroffer, adskilt af `;`, i formen `<variabel>(<objekt-id>)<enhed>`. `°` er Latin-1.
- En ny liste kræver et nyt `PARAMS`-element med en `rid`, der ikke er brugt, og at dens `rid` tilføjes `PARAM_LIST/has_params`.
- Det er endnu ikke kortlagt, hvilke variabelnavne simuleringen kan logge. Navne, der ikke logges, springes stille over. Det gælder fx `Tfloor`/`Tinlet` i Office2 og `ExtTmp(Outdoor)` i Testroom.

## Skrivning (fase 6)

- `set_value` ændrer kun teksten i feltelementer (direkte børn af et objekt) og gemmer altid i en
  **ny fil**: `<model>__v2.<ext>` ved siden af modellen (`__v3`, … hvis navnet er taget), eller i
  `output_path`. Inputfilen åbnes kun til læsning.
- Typen bevares:
  - Tal forbliver tal, med decimalpunktum. Komma afvises med et hint.
  - En enum forbliver en enum og skal være en værdi, der allerede bruges for feltet i modellen.
  - En reference skal være `#n` eller `$` og pege på et eksisterende objekt.
- Afvises: `u_value` (beregnes af BSim) og `<id>`.
- **Der findes intet XSD** for BSim's XML. BSim's skema findes kun som EXPRESS i STEP-koden.
  Validering efter hver ændring:
  1. Den gemte fil læses ind igen.
  2. `validate()` tjekker hængende referencer, objekter af samme type med forskellig feltliste og
     dublerede rid.
  3. `diff` mod inputfilen skal vise præcis de ønskede felter og intet andet. Ellers slettes den
     nye fil, og der meldes fejl.
- Filen skrives byte for byte som BSim: samme kodning (ISO-8859-1), CRLF og layout. Kun de ændrede
  linjer er forskellige.
- `diff_models(a, b)` matcher objekter på rid og viser ændrede felter og tilføjede eller fjernede
  objekter. Geometri tælles kun.

## Referencefelter: liste eller én reference

En værdi som `#5` kan være en liste med ét element eller én reference. Det kan ikke ses af
filen. Det står i BSim's klassedeklarationer (`DISMDL/*.h`, kun læst):
- Et medlem `STEPaggr *` er en **referenceliste** (`#1 #2`, tom = ingen).
- `Klasse *` eller `STEPselect` er **én reference** (`#n` eller `$`).
- Kun medlemmer, der står i klassens feltliste (`_p[]`), er XML-felter.
- XML-tagget kobles til klassen via registreringen `"TAG", PopKlasse, PushKlasse` i `.cpp`.

`tools/ref_fields_from_bsim.py` laver tabellen `server/bsim_mcp/adapter/ref_fields.json` for alle
106 objekttyper og afviser den, hvis den strider mod eksemplerne. Kør scriptet igen ved en ny
BSim-version.

Eksempler:
- `SYSTEM`: `has_component` er én reference, og `has_schedule` er en liste.
- `SCHEDULE`: `has_control` og `has_time_definition` er hver én reference.
- `THERMAL_ZONE`: `composed_of` og `has_service` er lister.
- `ROOM`: `behave_like` er én reference.
- `MIXING`: `air_source` er én reference (`STEPselect`).

## Kopiér og fjern objekter (v0.3, fase 1)

- **Kopi:**
  - Objektet kopieres med et nyt rid (højeste + 1) og skrives som sidste linje før `</DIS2>`, med
    samme layout som BSim.
  - Referencerne peger på de samme objekter som originalen (overfladisk kopi). Med `deep` kopieres
    de nævnte felters objekter også, ét niveau ned.
  - Kopiens `<id>` må gerne omdøbes.
  - Med `attach` kan kopien sættes på en referenceliste, fx `THERMAL_ZONE/has_service`.
- **Fjern:**
  - Objektet fjernes fra alle referencelister, der indeholder det.
  - Det afvises, hvis en enkelt reference peger på det.
  - Med `cascade` fjernes også de objekter, det pegede på, hvis intet andet bruger dem længere.
    Delte objekter bevares (i Office2 bruges TIME_DEFINITION #698 af flere skemaer).
- **Afvist:** geometri, `DIS_PROJECT`, `BUILDING`, `SITE`, `THERMAL_ZONE`, `ROOM`, `PARAM_LIST`,
  `CONSTRUCTION` og `WINDOOR`.
- **Verifikation efter gemning:** `validate()` uden fund, og `diff` viser præcis de forventede
  tilføjede og fjernede objekter og ændrede referencefelter. Ellers slettes filen.
- **Verificeret med BSimCLI 8.26.12.1 på Office2** (qLighting i ThermalZone246, året):

  | Variant | qLighting |
  |---|---|
  | Original | 232,6 kWh |
  | Kopi af belysningssystemet sat på zonen | 465,2 kWh (2×) |
  | Dyb kopi (`deep=["has_component", "has_schedule"]`) med halv last | 348,9 kWh (1,5×; originalen uændret) |
  | Belysningssystemet fjernet | 0 |

  At fjerne udluftningssystemet gav `qVenting` = 0. Alle varianter kørte med exit 0.
