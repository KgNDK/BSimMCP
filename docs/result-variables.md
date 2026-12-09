# Resultatvariabler (PARAMS)

Kilder:
- `TSBI5/TS97STAT.CPP` i BSim (tabellerne `StatParm SunradModel/SimZone/SimFace/SimWindoor::param[]`). Kun læst.
- BSim-vejledningens afsnit "Parametre i resultatloggen" (leveret af Mikkel).
- Variabelkataloget i en `.g97`-log fra en BSimCLI-kørsel af Testroom: 571 navne.
- En rigtig kørsel med en tilføjet resultatliste.

Kataloget ligger i `server/bsim_mcp/adapter/variables.py`. Testen `test_catalogue_matches_bsim_source` sammenligner det med kildekoden.

## Format

En post i `<param>` er `'Variabel(Objekt)enhed'`, og posterne er adskilt af `;`. Eksempel:

```
'Top(ThermalZone183)°C';'ExtTmp([Outdoor])°C';'SurfTmp1(Construction6)°C';'NetSun(S1)kW'
```

- **Stavemåden skal være nøjagtig, også store og små bogstaver.** Ellers springer BSimCLI posten over uden at melde fejl. `TzFloor` virker, mens `Tzfloor` forsvinder.
- **Vejrobjektet hedder `[Outdoor]` med klammer.** `ExtTmp(Outdoor)` forsvinder uden fejl, og derfor manglede udetemperaturen i Testroom-resultaterne.
- Objektet er `<id>` på THERMAL_ZONE, CONSTRUCTION eller WINDOOR. Åbninger som "Hole" er WINDOOR.
- Enheden skrives altid fra kataloget, som svarer til `.g97`.

## Grupper

BSimCLI slår alle fire loggrupper til (`tsbi5Sim.logFlg = 15` i `BSimCLI/ModelRunner.cpp`). Det svarer til hak i Weather, ThermalZones, Constructions og Windoors i BSim, så de skal ikke sættes i modellen.

| Gruppe | Objekt | Antal variabler |
|---|---|---|
| outdoor | `[Outdoor]` | 12 |
| zone | THERMAL_ZONE | 83 |
| construction | CONSTRUCTION | 25 + knudepunkter `T02`, `T03`, … (antallet afhænger af lagene). `MCnn`/`RHnn` kun med den udvidede fugtmodel |
| windoor | WINDOOR | 17 |

Alle navne med enhed og kort beskrivelse vises med værktøjet `list_result_variables`.

## Hvor vejledningen afviger fra BSim 8.26.12.1

| Vejledning | Rigtigt navn |
|---|---|
| `Tzfloor` | `TzFloor` |
| `SkyTemp` | `SkyTmp` |
| `SurfTemp1/2` (konstruktioner) | `SurfTmp1/2` |
| `RSurfr1/2` | `RSurf1/2` |
| `qHeat` (konstruktioner) | `qHeatCool` |
| `Humidif` i kg/time | `Humidif` med enheden kW i kildekoden |

Desuden findes en række navne i kildekoden, som vejledningen ikke nævner: `Ti`, `TiMean`, `DayIllum2`, `InVolMean`, `ExVolMean`, `qSunIn` … `qConvGap`, `WaterMassFlowSupply`, `qFaceBal`, `qSunAbs1/2` og `vbAngle`.

Mærket "M" (timemiddel) i vejledningen er ikke en del af navnet.

## Plugin-adfærd

- `run_simulation(variables=[...])` accepterer:
  - `'Top'`: alle zoner.
  - `'ExtTmp'`: ude.
  - `'Var(Objekt)'` eller `'Var(Objekt)enhed'`: ét objekt.
- Ukendte navne eller objekter afvises før kørslen med et forslag til det rigtige navn, fx "Mente du TzFloor?".
- Er modellens resultatliste tom, tilføjes standardlisten Top, qHeating, qVenting, qSunRad, qPeople og qLighting pr. zone samt ExtTmp.
- Listen skrives kun i kørselskopien.
