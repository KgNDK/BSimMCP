# Parametervariation

Pluginnet kan lave mange varianter af én basismodel, simulere dem parallelt med BSimCLI og samle
resultaterne i én tabel. Det erstatter den lokale Excel/AutoIt-løsning ("BSim Parameter Variation
(local version)", Simon Melgaard 2024; makroer af Frederik S. Mikkelsen 2017).

## Kilder

| Kilde | Indhold |
|---|---|
| `BSim_parameter_variation_user_guide.pdf` | Vejledning, lokal version og cloud-version (50 sider) |
| `BSim_ParameterVariation.xlsm` (Input Sheet, Sobol, Random, InputMatrix, VBA `Generate_Input`) | Opsætning og generering af modelfiler |
| `Parameter_variation_formula_examples.xlsx` | Eksempler på formler fra frø (0–1) til værdi |
| `BSim_ParameterVariation_data_treatment.py` | Efterbehandling: tidsfilter og nøgletal pr. model |

## Sådan virkede den gamle løsning

1. **Basismodel:** Den skal ligge i samme mappe som regnearket og have én resultatliste (pdf s. 24–26).
2. **Input Sheet:** Én række pr. parameter med følgende kolonner:
   - `Parameter Dim.` er kolonnen i sampling-fanen.
   - `SEEDS` = `INDEX(Sobol, Current_Sim, Dim)`.
   - `Expression` er en formel af frøet.
   - `Value` er den endelige værdi, fx `ROUND`/`CEILING` af udtrykket.
   - `X-path expression` angiver, hvor værdien skrives (pdf s. 11, 30).
3. **`Generate_Input` (VBA):**
   - Makroen kører for hver række r fra `Start row` til `End row` i sampling-fanen.
   - Den skriver værdien i **alle** elementer, som XPath'en rammer (`For Each Item In NodeList`).
   - Komma erstattes af punktum (`Replace(..., ",", ".")`).
   - Hver model gemmes som `Models/0001.xml`, `0002.xml`, …
   - Værdierne skrives i fanen `InputMatrix`, med én kolonne pr. parameterbeskrivelse.
4. **Fælles frø:** Flere parametre kan bruge samme `Parameter Dim.`, så de varierer sammen (fx alle
   vinduer). Ét udtryk kan også bruge flere frø (pdf s. 11).
5. **Sampling:** `Sobol`-fanen (10.000 rækker × 100 dim.) eller `Random`-fanen (`RAND()`) (pdf s. 12).
6. **Simulering:** AutoIt (`OATBSim.exe`) styrer BSim's brugerflade, én model ad gangen. Musen må
   ikke røres undervejs (pdf s. 34). Resultatet bliver `Results/0001_<Paramliste>.txt`.
7. **Efterbehandling (Python):**
   - Tidsfilter: `All`, `Inuse` (man–fre, time 9–16 = kl. 8–16), eller `Custom` (timer pr. ugedag og op til 6
     udelukkede perioder). `reverse_time` vender filteret om. Time n er timen, der slutter kl. n
     (pdf s. 37–38).
   - Nøgletal: `hours_above`, `hours_below` (grænsen tælles ikke med), `max`, `min`, `mean`
     og `sum` (pdf s. 39–40).
   - Kolonnenavn: `hours_above_27__Top(ThermalZone151)°C`.
   - En model, hvis resultat mangler, får en tom række.
   - Uddata er `treated_results.xlsx` med først de varierede input og derefter resultaterne. Til Data
     Explorer gemmes den som tab-separeret tekst med decimalpunktum (pdf s. 41–44, 50).

## Formel-eksemplerne (frø s ∈ [0, 1])

| Eksempel | Excel | Plugin |
|---|---|---|
| Kontinuert −4,5…7,3 | `=-4.5+s*(7.3--4.5)` | `range: [-4.5, 7.3]` |
| Diskret 1…7, trin 1 | `=IF(s=0,1,ROUNDUP(s*7,0))` | `range: [1, 7], step: 1` |
| Diskret 10…65, trin 5 | `ROUNDUP`-konstruktion | `range: [10, 65], step: 5` (lige stor sandsynlighed pr. niveau) |
| Diskret fra liste | `INDEX(kolonne, IF(s=0,1,ROUNDUP(s*n,0)))` | `values: [...]` |
| Opslag i tabel (række × kolonne) | `INDEX(tabel, ROUNDUP(s1*4), ROUNDUP(s2*3))` | `table: [[...], ...]`, `dim: [d1, d2]` |
| Normal (23, 1) inden for 21–25 | `NORM.INV(s,23,1)` afskåret, s=0 → 21, s=1 → 25 | `normal: {mean: 23, std: 1, min: 21, max: 25}` |
| Afledt af andre parametre | formel med flere frø | `expression: "ceil(Areal / 2)"` |

Indeks fra frø følger Excel præcist: `i = 1, hvis s = 0, ellers ceil(s·n)`.

## Pluginnets udgave

- **Parametre:** Hver parameter er en ordbog med `name` og `xpath`. `xpath` er en tekst eller en
  liste og kan udelades for en hjælpeparameter, der kun bruges i udtryk. Derudover skal der være
  præcis én af `range`, `values`, `normal`, `table`, `expression` eller `value` (konstant).
  - Valgfrie felter er `dim` (fælles frø), `step` og `decimals`.
  - XPath kan skrives som i regnearket (`DIS2/INFILTRATION/basic_air_change`) eller med `/` foran.
  - Skrivningen bruger den samme kontrol som `set_value`:
    - Kun felter kan sættes, og `u_value` og `id` afvises.
    - Tal skal forblive tal, og enums skal findes i modellen.
    - Hver model valideres og sammenlignes med basismodellen. Kun de ønskede felter må være ændret.
- **Sampling:**
  - `sobol`: scrambled Sobol fra scipy med fast `seed`. Fra række `start_row` springes de første
    rækker over, så en serie kan fortsættes. Frøene er **ikke** de samme som i Excel-arkets
    Sobol-fane (aftalt ved opstart af v0.1.0).
  - `random`: numpy med fast `seed`.
  - `grid`: alle kombinationer af diskrete niveauer (`values` eller `range` + `step`).
- **Mapper:** `<model-mappe>/variations/<model>_<tid>/` indeholder:
  - `models/0000.<ext>` (basismodellen) og `0001.<ext>`, …
  - `input_matrix.csv`
  - `variation.json`, som er den samlede tilstand: opsætning, værdier og kørsler.
- **Kørsel:**
  - BSimCLI kører i op til `workers` processer på én gang. Testet med 4 samtidige kørsler af Testroom:
    alle OK, og de tog samme tid som én kørsel.
  - Hver model får sin egen kørselsmappe under `runs/`.
  - `.g97` og `.s97` (ca. 20 MB) slettes, når kørslen er OK. BSimCLI 8.26.12.1 sletter dem ikke selv.
    Med `keep_raw` beholdes de.
  - Kørslen kan fortsættes: Modeller, der allerede er OK, springes over.
  - **Database:** Varianterne ligger i en anden mappe end basismodellen. Databasen findes derfor
    også ud fra basismodellens sted (`cli.start(database_from=...)`). `create_variation` advarer,
    hvis den ikke findes.
  - **Hængning ved opstart:** Testet med brugerens `Baseline.xml` (delt `XMLimport_1.mdb`) og fire
    workers. Én af seks kørsler hang med tom log og uden resultat i 600 s. Den kørte fint alene og
    kunne ikke genskabes i 3 × 6 samtidige kørsler.
    - Starterne spredes nu med 0,5 s.
    - En kørsel, der har brugt under 1 s CPU efter 60 s (Windows `GetProcessTimes`), stoppes og
      startes igen, højst 3 gange. Ellers får den status `HANG`.
    - Loggen kan ikke bruges som tegn, fordi BSimCLI bufrer den (`fprintf` uden flush,
      `CliContext.h:66-67`).
    - Bagefter: 4 × 6 kørsler med fire workers var alle OK.
- **NaN-resultater:** BSimCLI 8.26.12.1 afslutter af og til med exit 0, men skriver `-nan` i alle
  timer (testet på brugerens `Baseline.xml` med 81 modeller).
  - Med fire workers: 2/81, 0/81, 0/81 og 3/81 (med databasekopi pr. kørsel).
  - Én ad gangen: 3/81 og 1/81.
  - Det er hver gang andre modeller, og den samme model giver normale tal, når den køres igen.
  - Årsagen er ikke samtidighed eller den delte database. Det ligner en fejl i BSimCLI (fx
    uinitialiseret hukommelse) og bør meldes som et issue.
  - `cli.interpret` giver status `NAN_RESULTS` (ikke OK). Variationen kører sådanne modeller igen
    op til tre gange, og `variation_results` regner aldrig med NaN.
- **Resultater:**
  - Samme nøgletal og tidsfilter som det gamle script, og samme kolonnenavne.
  - Uddata er `<navn>.xlsx` og `<navn>_dataexplorer.txt` (tab, decimalpunktum).
  - Værktøjet svarer kort med min, median og maks pr. nøgletal og Spearman-korrelation mellem input
    og nøgletal (sensitivitet).

## PCP (fra `Local_PlotlyPCP/PlotlyPCP.py` og appendiks A "PCP tool")

Det oprindelige værktøj er en lokal Dash-app. Pluginnet laver i stedet én selvstændig HTML-fil
(aftalt: ingen server). plotly.js er lagt ind i filen, så den virker offline.

| Dash-værktøjet | `variation_pcp` |
|---|---|
| Excel med fanerne Inputs og Results og `RESULT_COLUMNS` | Data fra `variation_results` (samme nøgletal og tidsfilter); `outputs` vælger kolonner |
| `DROP_INPUT_*` | Input, der ikke varierer, udelades automatisk og listes |
| Tekst-input bliver koder med etiketter | Det samme, i rækkefølgen fra `values` |
| `COLOR_VALUE` og den trinvise farveskala med 20 trin (grøn = lavest) | `color_by` og samme skala; kan skiftes på siden |
| Histogrammer som shapes på overlejrede y-akser | Det samme; følger filteret |
| Filtertabel (min/maks), synlige løsninger, min/maks-tabel | Det samme, plus CSV-eksport af de synlige |
| TOM (`_tom_rep_local`, Q = N/2, KS-afstand, normaliseret pr. output, Dummy) | Porteret til numpy (alle data) og JavaScript (synlige løsninger, J = 100, mindst 30) |

**Kontrol af TOM-porten** på de 78 modeller med resultat:
- Rangeringen er den samme som med de originale `_ks2_distance` og `_tom_rep_local`, og tallene ligger
  inden for støjen (Personer 62,6 % original mod 64,3 % plugin).
- Browser-versionen (node) gav 63,9 % mod Pythons 64,3 %.
- `ks2` er lig med `scipy.stats.ks_2samp`.

Den globale TOM med fællesmængde over alle outputs bruges ikke, fordi Dash-appen viser den lokale pr.
output. Konvergensplottene (matplotlib) er udeladt.

## Målsøgning (`find_value`, v0.3 fase 3)

- **Spørgsmål:** Hvilken værdi af én parameter, tættest på den foretrukne ende af [low, high],
  opfylder stadig alle krav? Fx laveste luftskifte eller flest personer.
- **Metode:**
  - Første runde simulerer `workers` jævnt fordelte værdier inkl. begge ender.
  - Hver runde finder derefter det interval, hvor kravene skifter fra ikke opfyldt til opfyldt
    (set fra den foretrukne ende), og simulerer `workers` værdier inde i det.
  - Søgningen stopper, når intervallet er ét `step` bredt.
  - Alle værdier ligger på gitteret `low + k·step`.
  - Den bruger samme kørsel som variationer (forskudt start, vagthund og genkørsel ved NaN) og
    samme verifikation af modelkopier (`write_variant`).
- **Antagelse:** Effekten er monoton. Skifter de testede værdier mere end én gang mellem
  opfyldt og ikke opfyldt, meldes det i `note`.
- **Mappe:** `<model>/searches/<model>_<tid>/` med `search.json`, `models/x_<værdi>.xml` og
  `runs/`. Der simuleres kun de variabler, kravene bruger.
- **Verificeret med BSimCLI:**

  | Model | Spørgsmål | Svar | Forbrug |
  |---|---|---|---|
  | Office2 | Største `LIGHTING/general`, der giver qLighting ≤ 150 kWh/år | 0,08 kW (141,5 kWh; 0,09 giver 154,5) | 9 simuleringer, 3 runder, 11 s |
  | Brugerens Baseline.xml | Flest personer med ≤ 150 timer over 27 °C i brugstiden | 6 personer (127 t; 7 giver 156) | 7 simuleringer, 2 runder, 6 s |

  Office2 er lineær (37,3 + 1302·general kWh), hvilket giver 232,6 kWh ved 0,15 som i originalen.

## Pareto-front (`variation_pareto`)

- Fronten består af de modeller (basis undtaget), som ingen anden model er mindst lige så god
  som på alle mål og bedre end på mindst ét. Målene er `min` eller `max` pr. kolonne.
- Kolonnerne kommer fra `variation_results` (samme `metrics` og `time`).
- Resultatet skrives som `pareto.csv` (semikolon, UTF-8 med BOM til Excel).
- På brugerens 80 modeller med timer over 27 °C og maks. temperatur er fronten én model, fordi
  de to mål hænger tæt sammen. Det er forventeligt.
