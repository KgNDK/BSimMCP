<!-- Brugervejledning til BSimCLI, leveret af Mikkel 2026-12-09. Gengivet uændret. -->

# BSimCLI – kør BSim fra kommandolinjen

**BSimCLI** simulerer en BSim-model uden at åbne BSim's brugerflade. Du giver den en model og en fil, resultatet skal skrives til. BSimCLI læser modellen, henter konstruktioner og materialer fra databasen, simulerer og skriver resultaterne. Der vises ingen vinduer og ingen dialogbokse undervejs.

Det er nyttigt, når du vil

- køre mange varianter af en model, fx i et parameterstudie eller en optimering,
- styre BSim fra et script (Python, PowerShell, en batch-fil),
- køre simuleringer automatisk, fx som en del af en test.

BSimCLI regner med præcis den samme beregningskerne som BSim. En model, der simuleres i BSimCLI, giver det samme resultat som i BSim med de samme indstillinger.

> **Undtagelse:** Grænserne for overtemperaturtimer gemmes ikke i modellen,
> men i BSim's indstillinger på din maskine. BSimCLI bruger altid 24, 26, 27
> og 20 °C. Har du andre grænser i BSim, kan antallet af timer over og under
> grænserne være forskelligt. Alle andre resultater er ens.

## Før du starter

- **Licens:** BSimCLI kræver en gyldig BSim-licens på maskinen, ligesom BSim.
- **Modellen skal kunne simuleres i BSim.** Den skal have en database, en vejrdatafil, en simuleringsperiode og mindst én resultatliste (*Params*), der bestemmer, hvilke resultater der skrives.
- **Gem modellen fra BSim først.** BSimCLI bruger de indstillinger, der er gemt i modellen: periode, tidsskridt og beregningsvalg som XSun og Longwave Radiation.

`BSimCLI.exe` ligger i samme mappe som BSim.

## Hurtig start

Åbn en kommandoprompt og skriv:

```
BSimCLI.exe --model "C:\Projekter\Kontor\Kontor.xml" --results "C:\Projekter\Kontor\resultat.txt"
```

Når simuleringen er færdig, står resultaterne i `resultat.txt`, og BSimCLI skriver `Simulation completed successfully`.

## Argumenter

Rækkefølgen er ligegyldig, og der skelnes ikke mellem store og små bogstaver. Sæt stier med mellemrum i anførselstegn.

| Argument | Betyder |
|---|---|
| `--model <sti>` | **Krævet.** Modellen, der skal simuleres (`.xml`, `.disxml` eller `.dis`). |
| `--results <sti>` | **Krævet.** Filen, resultaterne skrives til. Findes den, overskrives den. |
| `--params <navn>` | Hvilken resultatliste (*Params*) i modellen der skal bruges. Uden dette argument bruges den første resultatliste, der har et navn. |
| `--database <sti>` | Databasen, der skal bruges, hvis modellens egen database ikke kan findes (se *Hvordan databasen findes*). |
| `--options <tal>` | Overstyrer modellens beregningsvalg for denne kørsel (se *Beregningsvalg med --options*). Modelfilen ændres ikke. |
| `--log <sti>` | Skriver en detaljeret log til en fil i stedet for til skærmen. |
| `--quiet` | Skriver intet til skærmen undervejs. Fejl vises stadig. Med `--log` skrives loggen stadig fuldt ud til filen. |
| `--resave <sti>` | Simulerer ikke. Læser modellen og gemmer den igen under det nye navn. Formatet følger filendelsen. Bruges til at kontrollere, at en model kan gemmes og genåbnes uændret. `--results` er ikke nødvendig her. |

### Eksempler

Kør med en bestemt resultatliste og log til fil:

```
BSimCLI.exe --model Kontor.xml --results Kontor_aar.txt --params "Årsoversigt" --log Kontor.log
```

Kør modellen med både XSun og Longwave Radiation slået til, uden at ændre modellen (se tabellen nedenfor):

```
BSimCLI.exe --model Kontor.xml --results Kontor_D.txt --options 1043
```

## Resultatfilen

Resultatfilen er en tekstfil med en tabel, hvor kolonnerne er adskilt af tabulatortegn. Der er en kolonne for hver størrelse i den valgte resultatliste. Den kan åbnes direkte i Excel eller læses ind i fx Python.

Tallene skrives med **komma som decimaltegn**, uanset maskinens landeindstillinger, så resultaterne er ens på alle maskiner.

Ud over resultatfilen opretter simuleringen de samme filer ved siden af modellen, som BSim selv gør (bl.a. `.s97`- og `.g97`-filer). Dem kan du åbne i BSim's resultatvisning, hvis du vil se time-for-time-resultater.

## Hvordan databasen findes

BSimCLI leder efter databasen i denne rækkefølge og bruger den første, der findes:

1. Den database, der er gemt i modellen.
2. En database med samme filnavn i modellens egen mappe. Det skrives i loggen, når den bruges.
3. Databasen angivet med `--database`.

Findes ingen af dem, stopper BSimCLI med fejlkode 31.

> **Bemærk:** Her opfører BSimCLI sig anderledes end BSim. BSim beder dig vælge
> databasen, hvis den ikke er, hvor modellen siger. BSimCLI kan ikke spørge,
> så den bruger en database med samme navn i modellens mappe, hvis den findes.

Vejrdatafilen findes på samme måde som i BSim: først den sti, der står i modellen, og ellers en fil med samme navn i BSim's mappe `Climate`.

## Beregningsvalg med --options

`--options` erstatter alle modellens beregningsvalg på én gang. Tallet er summen af værdierne for de valg, der skal være slået til:

| Værdi | Beregningsvalg (fanen Options i BSim) |
|---:|---|
| 1 | Optimized Simulation |
| 2 | XSun Distribution |
| 4 | Moisture Transport |
| 8 | Longwave Rad. to Sky |
| 16 | Longwave Radiation |
| 32 | Latent Heat |
| 0 / 64 / 128 / 192 | Solar Rad. Model: Petersen / Muneer / Lund / Perez |
| 512 | Glazing Temp |
| 1024 | NatVent (BSim sætter den altid) |
| 2048 | Thermal Bridge |
| 8192 | Multizone Model (beta) |
| 16384 | Reg. System Time Step |

**Eksempel:** Optimized (1) + XSun (2) + Longwave Radiation (16) + NatVent (1024) = **1043**.

> **Tip:** Det letteste er at se, hvilket tal modellen selv har. Kør BSimCLI
> én gang med `--options` og et vilkårligt tal og `--log`. Loggen skriver
> `--options <dit tal> overrides model options <modellens tal>`. Læg så til og
> træk fra ud fra modellens tal.

Tallet skal være et helt tal mellem 0 og 32767. Alt andet giver fejlkode 10, så en tastefejl ikke stille kører modellen med alle valg slået fra.

Nogle valg kræver noget ud over selve modellen. BSimCLI stopper med fejlkode 32 i stedet for at simulere, hvis

- **Moisture Transport (4)** er valgt, men databasen ikke har fugtdata,
- **Multizone Model (8192)** er valgt, men BSimNv ikke er installeret på maskinen.

I BSim er de to felter grå i de tilfælde.

## Fejlkoder

BSimCLI afslutter altid med en kode, som et script kan læse (i en batch-fil `%ERRORLEVEL%`, i PowerShell `$LASTEXITCODE`). Ved fejl skrives desuden præcis én linje på formen

```
ERROR <kode> <besked>
```

til standardfejl (*stderr*). Linjen er beregnet til at kunne læses automatisk. Detaljerne står i loggen.

| Kode | Betyder | Typisk årsag |
|---:|---|---|
| 0 | Simuleringen gik godt | |
| 10 | Forkerte argumenter | Et argument er stavet forkert eller mangler sin værdi, `--model` eller `--results` mangler, eller `--log`-filen kan ikke oprettes. |
| 20 | Licensfejl | Der er ingen gyldig BSim-licens på maskinen. |
| 30 | Modellen kan ikke læses | Filen findes ikke, eller den kan ikke læses som en BSim-model. |
| 31 | Modellen er ikke klar til simulering | Databasen eller vejrdatafilen findes ikke, simuleringsperioden mangler, eller resultatlisten fra `--params` findes ikke. |
| 32 | Beregningsvalg kan ikke bruges | Fugt uden fugtdata i databasen eller Multizone uden BSimNv (se ovenfor). |
| 40 | Simuleringen fejlede | Beregningen stoppede undervejs, fx fordi view factors ikke kunne beregnes for en zone. Se loggen. |
| 50 | Resultatet kan ikke skrives | Resultatfilen kan ikke oprettes (forkert mappe, ingen skriveadgang, filen er åben i et andet program). |
| 60 | Intern fejl | En uventet fejl i BSimCLI. Kontakt support og send modellen og loggen med. |

BSimCLI tjekker, at resultatfilen kan oprettes, *før* simuleringen starter. En forkert sti opdages altså med det samme og ikke først efter en lang simulering.

## Mange simuleringer

Hver kørsel af BSimCLI simulerer én model. Vil du køre flere på én gang, starter du flere BSimCLI'er ved siden af hinanden. Hver kørsel er sin egen proces, så de påvirker ikke hinanden.

Læg hver variant i **sin egen mappe** eller giv den **sit eget filnavn**. Simuleringen skriver filer ved siden af modellen, og to kørsler af samme modelfil vil skrive i de samme filer.

Eksempel i PowerShell, der kører alle modeller i en mappe og samler de fejlede:

```powershell
foreach ($m in Get-ChildItem .\Varianter\*.xml) {
    & "C:\Program Files\BSim\BSimCLI.exe" --model $m.FullName `
        --results ($m.FullName -replace '\.xml$', '_res.txt') `
        --log ($m.FullName -replace '\.xml$', '.log') --quiet
    if ($LASTEXITCODE -ne 0) { "$($m.Name): fejlkode $LASTEXITCODE" }
}
```

## Se også

- Simuleringsindstillinger: fanen Options
- Resultatlister (Params)
- XSun og Longwave Radiation
