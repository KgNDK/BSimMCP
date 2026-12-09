# BSimCLI – kontrakt

Status: godkendt ved CHECKPOINT 1 (2026-12-09). BSim's egen brugervejledning ligger i `docs/reference/bsimcli-brugervejledning.md` og bekræfter flag, exit codes og databaseopslag herunder. Kilde: BSimCLI 8.26.12.1 kørt mod `examples/`, plus BSimCLI-kildekoden i BSim-repoet. Den blev kun læst, ikke ændret: `BSimCLI/ArgsParser.cpp`, `CliContext.h`, `BSimCLI.cpp`, `ModelRunner.cpp` ved commit `ac97268`.

Brugt installation: `C:\Program Files (x86)\BUILD\BSim\BSim 8.26.12.1\BSimCLI.exe`

## Hjælpetekst

BSimCLI har **ingen** `--help`. `--help`, `-h` og `/?` giver alle `ERROR 10 Unrecognized or incomplete argument: …` og exit 10. Flaglisten herunder kommer derfor fra `ArgsParser.cpp`.

## Flag

Flagnavne er ikke følsomme for store og små bogstaver. Hvert flag med værdi tager præcis ét argument.

| Flag | Krævet | Betydning |
|---|---|---|
| `--model <sti>` | ja | Modelfil. Parseren vælges ud fra filformatet, ikke filendelsen (STEP-XML for `.disxml`/`.bsimxml`/`.xml`, ellers STEP-tekst `.dis`). `/` erstattes af `\`. |
| `--results <sti>` | ja (undtagen ved `--resave`) | Resultatfil (TSV), se nedenfor. Stien prøves åbnet til skrivning **før** simuleringen, så en dårlig sti fejler hurtigt med exit 50. |
| `--params <navn>` | nej | Navnet på det `PARAMS`-element (outputvariabel-sæt), der skal bruges. Mangler flaget, bruges det første `PARAMS` med et navn, der ikke er tomt. |
| `--log <sti>` | nej | Detaljeret log til fil. Uden flaget går loggen til stdout. |
| `--database <sti>` | nej | Materialedatabase (`.disdb`). Bruges **kun som sidste udvej**, se "Opslag af database". |
| `--options <n>` | nej | Heltal 0–32767, der erstatter hele modellens `DIS_PROJECT/options`-bitmaske. Bits står i `docs/xml-structure.md`. |
| `--resave <sti>` | nej | Læser modellen og skriver den tilbage til `<sti>` uden at simulere. `.bsimxml`/`.disxml`/`.xml` gemmes som XML, andre endelser som STEP-tekst. Kræver ikke `--results`. |
| `--quiet` | nej | Undertrykker loggen på stdout, når der ikke er givet `--log`. En `--log`-fil får altid fuld detalje. |

Eksempel (verificeret):

```
BSimCLI.exe --model "C:\work\Office2.disxml" --results "C:\work\Office2.results.tsv" --log "C:\work\Office2.log"
```

## Exit codes

Hver exit-kode, der ikke er 0, ledsages af præcis én linje på stderr: `ERROR <kode> <besked>`.

| Kode | Navn | Betydning | Verificeret |
|---|---|---|---|
| 0 | OK | Simulering gennemført, resultat skrevet | ja (begge eksempler) |
| 10 | BAD_ARGS | Ugyldige argumenter, mangler `--model`/`--results`, eller `--log` kan ikke åbnes | ja (`--help`, mangler `--results`) |
| 20 | LICENSE | Ingen gyldig BSim-licens | nej |
| 30 | MODEL_LOAD | Modellen findes ikke, kan ikke parses eller har et for nyt filformat | ja (sti findes ikke) |
| 31 | MODEL_INCOMPLETE | Database-import, vejrfil, simuleringsparametre eller ukendt `--params` | ja (`--params NoSuch`) |
| 32 | OPTIONS_UNSUPPORTED | Options-masken kræver noget, der mangler (fugt uden fugtdata, MZM uden BSimNv) | nej |
| 40 | SIMULATION | Simuleringen fejlede | nej |
| 50 | RESULT_WRITE | `--results`/`--resave` kan ikke skrives, eller loggen har ingen zoner | ja (mappe findes ikke) |
| 60 | INTERNAL | Uventet intern fejl | nej |

Ved 31 står den konkrete årsag (fx "Missing or unreadable weather file: …") i loggen, ikke på stderr.

## Opslag af afhængigheder

**Vejrfil** (`SITE/weather_file`): Først prøves stien, som den står i modellen. Findes filen ikke, prøves `<BSimCLI-mappe>\Climate\<filnavn>`. Begge eksempler peger på en gammel BSim10-sti, der ikke findes, og bruger derfor `…\BSim 8.26.12.1\Climate\Danmark.dry`.

**Database** (`DIS_PROJECT/database`), i denne rækkefølge:
1. stien i modellen (en relativ sti regnes fra modelfilens mappe)
2. en fil med samme filnavn i **modelfilens mappe**
3. `--database <sti>`

Konsekvens for pluginnet: Når en model kopieres til en arbejdsmappe, skal databasen enten ligge ved siden af kopien, eller også skal `--database` gives. Eksemplerne peger på `C:\Development\BSim\.testmodels\SBIDATA.disdb`. Derfor ligger en kopi af `SBIDATA.disdb` i `examples/`.

## Output

| Fil | Hvor | Format |
|---|---|---|
| `--results`-filen | hvor du angiver | TSV, se nedenfor |
| `--log`-filen | hvor du angiver | Tekst: valgt Params, initialisering, lagopdeling pr. konstruktion, til sidst `Result written to …` og `Simulation completed successfully` |
| `<model>.g97` | **ved siden af modelfilen** | Binær timelog (12–20 MB for eksemplerne). Bruges ikke af pluginnet. |
| `<model>.s97` | **ved siden af modelfilen** | Binær statistikfil (60–110 kB). Bruges ikke af pluginnet. |

BSim-regressionstestene nævner også `.dbk` som biprodukt. Den opstod ikke her.

**Konsekvens:** BSimCLI skriver altid filer ved siden af modellen. Derfor skal pluginnet køre på en **kopi af modellen i en kørselsmappe**, aldrig på inputfilen der, hvor den ligger.

### Resultatfilens format (`--results`)

`--results`-filen **er** resultat-.txt'en (bekræftet af Mikkel). Brugervejledningen bruger fx `resultat.txt`. Navnet bestemmer du selv, og pluginnet kalder den `<model>_res.txt`.

**Resultatliste (`PARAMS`):** Indholdet styres af resultatlisten. En liste kan sættes ind i modellen som et `PARAMS`-element under `PARAM_LIST/has_params` og vælges med `--params <navn>`. Så kan pluginnet selv bestemme, hvilke variabler der skrives, uden at modellen først skal åbnes i BSim. Formatet står i `docs/xml-structure.md`.

**Overtemperaturgrænser:** BSimCLI bruger altid 24, 26, 27 og 20 °C. BSim's GUI kan være sat til andre grænser på maskinen. Antallet af timer over/under grænserne i `.s97` kan derfor afvige fra GUI'en. Pluginnet regner selv timer over grænser ud fra timetemperaturerne i resultatfilen.

- Tab-separeret, én overskriftslinje, derefter én linje pr. time.
- Encoding **cp1252** (`°` er byte `0xB0`).
- **Komma som decimaltegn**, uanset maskinens locale (BSimCLI sætter selv locale "Danish").
- Kolonner: `Year`, `Month`, `Day`, `Hour` (1–24), derefter én kolonne pr. variabel i formatet `<variabel>(<objekt-id>)<enhed>`, fx `Top(ThermalZone183)°C`, `qHeating(ThermalZone246)kW`, `qFaceBal(Construction6)kW`.
- Hvilke variabler der kommer med, bestemmes af det valgte `PARAMS`-element. Variabler i `PARAMS`, som simuleringen ikke logger, springes stille over. Office2's Params nævner fx `Tfloor` og `Tinlet`, men de findes ikke i outputtet.
- Energikolonner (`q…kW`) er timemiddel i kW, altså kWh pr. time. De fleste har 6 decimaler, `qSunRad` har 3. Temperaturer har 2 decimaler.
- Perioden følger `DIS_PROJECT/start_time`–`end_time`. For begge eksempler er den `2011.1.1`–`2011.12.29`, altså 8712 timer og ikke 8760.

Målte tal: Office2 har 26 kolonner og 8712 rækker (1,7 MB). Testroom har 39 kolonner og 8712 rækker (2,8 MB). Kolonnetallet inkluderer de 4 tidskolonner.

### Tom resultatliste giver exit 0 uden data

Er den valgte `PARAMS`-liste tom (`<param></param>`), skriver BSimCLI kun overskriften `Year Month Day Hour` og melder alligevel exit 0 og `Simulation completed successfully`. Det er set med `Testroom_8.26.12.1.bsimxml`. Pluginnet behandler en resultatfil uden datarækker som status `NO_DATA`. Er listen tom, tilføjer `run_simulation` automatisk en standardliste i kørselskopien.

### Stavefejl i resultatlisten

En post med forkert stavemåde eller ukendt objekt springes over uden fejl, fx `Tzfloor` eller `ExtTmp(Outdoor)` i stedet for `ExtTmp([Outdoor])`. Se `docs/result-variables.md`.

## Køretid

Office2 tog ca. 2 s og Testroom ca. 1 s (vægur, inkl. opstart). BSim-baseline angiver 1,7 s og 1,2 s. Så små modeller kan køre blokerende. Om større modeller kræver `start_simulation`/`get_simulation_status`, vurderes i fase 5.

## Faldgruber fundet under udforskningen

- **Kør med Windows-stier via en almindelig processtart.** Det virker fra PowerShell (`Start-Process`) og bør virke fra Pythons `subprocess` med liste-argumenter. Det samme kald fra Git Bash gav `ERROR 30 Model file not found` på en fil, der fandtes. Årsagen er ikke undersøgt, men er sandsynligvis MSYS' omskrivning af argumenter. Brug derfor ikke Git Bash til at starte BSimCLI.
- **Én simulering pr. proces.** BSimCLI er bygget sådan med vilje, fordi TSBI5 har global tilstand. Parallelle kørsler skal være separate processer, helst i hver sin mappe.
- BSimCLI er et Windows-subsystem-program. Output fanges korrekt, når stdout/stderr omdirigeres.
