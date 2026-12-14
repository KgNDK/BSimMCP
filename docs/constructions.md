# Konstruktioner og databasen

Status: v0.3 fase 5 (2026-12-09). Kilde: BSim's kildekode (kun læst), databasefilerne og kørsler
med BSimCLI 8.26.12.1.

## Hvor lagene ligger

- Modellens `CONSTRUCTION` peger med `of_type` på et `CONSTRUCTION_ELEMENT` (opbygningen), som har
  `sfb`, `name`, `thickness` og `resistance`. Lagene står **ikke** i XML'en (`composed_of` er tom
  i alle eksempler).
- Ved simulering henter BSimCLI lagene fra databasen efter `sfb` for hvert element
  (`BSimCLI/ModelRunner.cpp:196-212`, `DISDB5/EXPORT.CPP:61-101`). Derefter regnes `resistance`,
  `thickness` og hver konstruktions U om.
- **Lag i modellen bruges ikke.** Før opslaget kalder BSimCLI `Building::RemoveDBElements`
  (`DISMDL/SPAC2.cpp:456`), der sletter alle lag (`ASPECT`) og materialer (`LAYERED_MATERIAL`) i
  modellen og tømmer hvert elements `composed_of`. (Rettet 2026-12-14: tidligere stod her, at lag i
  modellen blev brugt.) En ny opbygning skal derfor ligge i databasen.
- Formler:
  - `ConstructionElement::CalcResistAndThick` (`DISMDL/COMP2.cpp:303-331`): tykkelse = summen af
    lagene; R = Σ (lag.resistance + tykkelse/λ) for lag med λ > 0 og tykkelse > 0.
  - `Construction::CalcUValue` (`DISMDL/ENCL.cpp:209-238`): U = 1 / (R + Σ finish.Rcomb). Rcomb er
    finishens `r`, når r > 0, ellers en standardværdi efter fladetype (`ENCL.cpp:505`).

## Databasefilen (`.disdb`)

- En Access 97/2000-fil (Jet 3/4). Microsofts 64-bit ACE-driver nægter at åbne den ("created with
  a previous version"). Den 32-bit Jet-driver kan, men kræver 32-bit Python.
- Pluginet læser den med det rene Python-bibliotek **access-parser 0.0.6** (Apache-2.0; afhænger
  af construct (MIT) og tabulate (MIT)). Filen åbnes kun til læsning (`open(path, "rb")`).
- **Krydstjek:** alle rækker i `building_element`, `layer`, `material`, `construction_material`,
  `finish_material` og `frame_material` er identiske mellem access-parser og 32-bit Jet ODBC for
  både `examples/SBIDATA.disdb` og installationens `BSim2011.disdb`. `glazing_material` i
  SBIDATA (Jet 3) læses **forkert** (tomme felter) af access-parser og læses derfor med Jet-driveren
  (se nedenfor). I BSim2011.disdb (Jet 4) er den ens med Jet ODBC. Vinduer og døre: se `docs/windows.md`.
- Tabeller der bruges:

  | Tabel | Felter |
  |---|---|
  | `building_element` | `sfb`, `name`, `unit`, `lifetime` |
  | `layer` | `part_of` (elementets sfb), `made_of` (materialets sfb), `order`, `thickness`, `resistance` |
  | `material` | `sfb`, `name`, `unit`, `density` |
  | `construction_material` | `made_of`, `lambda`, `cp` |

- Databasen findes som `DIS_PROJECT/database` i modellen, ellers ved siden af modellen
  (`cli.resolve_database`, samme regel som ved kørsel).

## Værktøjerne

- `list_constructions`: opbygningerne i modellen med lag fra databasen, antal brugere og U.
  Afviger databasen fra de gemte værdier, siges det (BSimCLI bruger databasen).
- `search_constructions`: søg i databasens opbygninger efter sfb eller navn.
- `set_construction`: peg konstruktioner på en anden opbygning. Et element med samme sfb i modellen
  genbruges, ellers tilføjes en kopi af et eksisterende element med databasens værdier. Tykkelse,
  modstand og U skrives, som BSim regner dem. Kun uigennemsigtige opbygninger.

## Nye opbygninger og materialer i databasen

- `search_materials`: materialer efter sfb eller navn, `kind` = construction (λ, densitet, cp),
  glazing (Ug, g, LT), frame (U) eller all.
- `make_material`: et nyt materiale (`material` + `construction_material`, `glazing_material` eller
  `frame_material`). sfb `MCP.M001` (konstruktion), `aMCP.G001` (rude), `MCP.F001` (karm). Grænser:
  λ 0,001-500, densitet 0-25000, cp 1-10000, Ug 0,05-25, g og LT 0-1, karm-U 0,01-25.
- `make_construction`: en ny opbygning af lag (materiale + tykkelse i m, evt. ekstra modstand),
  yderst først. Et lag kan have et nyt materiale direkte (`{"name", "lambda", "density", "cp"}`). Skrives som én række i `building_element` og én pr. lag i `layer` (`part_of` = ny
  sfb, `order` 0, 1, ...), præcis de felter `ExportBuildElemConst` læser. sfb er `MCP.001`,
  `MCP.002`, ... medmindre en anden gives. En sfb, der findes, afvises.
- `make_window`: se `docs/windows.md`.
- Skrivning: access-parser kan kun læse. Filen skrives med Jet 4.0 OLE DB-driveren, der findes i
  alle Windows, men kun til 32-bit processer. Derfor kører `adapter/dbwrite.ps1` i 32-bit PowerShell
  (`SysWOW64`), med parametre og alle rækker i én transaktion. Findes en nøgle allerede (sfb i
  `building_element` eller `material`, lag for den nye sfb), skrives intet. Samme script læser en
  tabel (`mode: read`), som bruges til glasdata, access-parser ikke kan læse. Tomme tekstfelter skrives som NULL (`unit` må ikke
  være en tom streng). Bagefter læses elementet tilbage med access-parser og R sammenlignes.
- Hvor der skrives:
  - standard: en **kopi** af modellens database ved siden af den nye model (`Office2__v2.disdb`),
    og den nye model får `DIS_PROJECT/database` sat til kopien (absolut sti). Den oprindelige database
    røres ikke.
  - `in_place=true`: i modellens egen database, efter en backup (`.disdb.bak-<tid>`). Så kan andre
    modeller også bruge opbygningen.
- Fejler noget efter kopien er lavet, slettes kopien igen.

## Verificeret

- De gemte `resistance`/`thickness` i Office2 er lig databasens beregning for alle seks elementer.
- Efter `set_construction` giver `BSimCLI --resave` præcis samme `u_value` og `thickness` for alle
  31 konstruktioner, også for et nyt element (21.10.11, R = 2,65934, U 2,815 → 0,343).
- Office2 med uisoleret beton (21.10.04) i stedet for 21.10.12 på 18 konstruktioner: varmeforbruget
  stiger fra 2351 til 2404 kWh, og zonen bliver koldere. Varmeanlægget er på 1 kW og kører allerede
  fuldt om vinteren, så forbruget kan ikke stige meget.
- `make_construction` (2026-12-14, BSimCLI 8.26.12.1): Office2 med en ny væg (beton 100, Min. wool 39
  250, beton 150; MCP.001) i stedet for 21.10.12 på 18 konstruktioner. `--resave` giver samme R
  (6,5293), tykkelse (0,5) og U (0,149/0,151) som værktøjet. Kørselsloggen deler isoleringen i
  5 × 0,05 m (originalen 2 × 0,06 m), så BSimCLI har hentet opbygningen fra databasekopien.
  Varmeforbruget falder fra 2351 til 2348 kWh (varmeanlægget er mættet om vinteren).
- Den "STEP error … Reference to wrong object type ''", som `--resave` skriver for et element med tom
  `composed_of`, kommer også ved `set_construction` og stopper ikke indlæsningen.
