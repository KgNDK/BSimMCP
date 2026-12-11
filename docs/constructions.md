# Konstruktioner og databasen

Status: v0.3 fase 5 (2026-12-09). Kilde: BSim's kildekode (kun læst), databasefilerne og kørsler
med BSimCLI 8.26.12.1.

## Hvor lagene ligger

- Modellens `CONSTRUCTION` peger med `of_type` på et `CONSTRUCTION_ELEMENT` (opbygningen), som har
  `sfb`, `name`, `thickness` og `resistance`. Lagene står **ikke** i XML'en (`composed_of` er tom
  i alle eksempler).
- Ved simulering henter BSimCLI lagene fra databasen efter `sfb` for hvert element med tom
  `composed_of` (`BSimCLI/ModelRunner.cpp:177-189`, `DISDB5/EXPORT.CPP:61-101`). Derefter
  regnes `resistance`, `thickness` og hver konstruktions U om (`ModelRunner.cpp:191-195`). Har et
  element lag i modellen, bruges de, og databasen bruges ikke.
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
  SBIDATA (Jet 3) læses **forkert** (tomme felter). I BSim2011.disdb (Jet 4) er den ens med Jet
  ODBC. Vinduer og døre: se `docs/windows.md`.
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

## Verificeret

- De gemte `resistance`/`thickness` i Office2 er lig databasens beregning for alle seks elementer.
- Efter `set_construction` giver `BSimCLI --resave` præcis samme `u_value` og `thickness` for alle
  31 konstruktioner, også for et nyt element (21.10.11, R = 2,65934, U 2,815 → 0,343).
- Office2 med uisoleret beton (21.10.04) i stedet for 21.10.12 på 18 konstruktioner: varmeforbruget
  stiger fra 2351 til 2404 kWh, og zonen bliver koldere. Varmeanlægget er på 1 kW og kører allerede
  fuldt om vinteren, så forbruget kan ikke stige meget.
