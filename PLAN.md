# Arbejdsplan: BSim MCP-plugin

Dec 9, 2026 · @Mikkel

## Formål og rammer

Målet for dag 1 er et installerbart Claude-plugin, bsim-plugin, hvor Claude kan læse en BSim-model (XML), lave en ændring i en kopi og køre en simulering via BSimCLI. Claude Code udfører planen, og Mikkel godkender ved fire checkpoints.

- **Adskilt fra BSim:** Pluginnet ligger i sit eget repo og bruger kun BSimCLI og XML-formatet. Ingen ændringer i BSim-koden.
- **Installeres som Claude-plugin:** .claude-plugin/plugin.json, .mcp.json og en marketplace-fil, så det kan installeres direkte fra Claude.
- **Kører lokalt på Windows:** Serveren skal kunne kalde BSimCLI, så den kører på en maskine med BSim installeret.
- **Teknologi:** Python 3.11+, den officielle mcp SDK (FastMCP), lxml, pytest og uv til afhængigheder.
- **Klar til Rust-kernen:** Al viden om CLI og XML ligger i ét adapter-modul, så værktøjerne kan pege på en ny kerne senere.

## Regler for Claude under udførelsen

1. Arbejd kun i bsim-mcp-repoet. Rør aldrig BSim-repoet eller BSim-installationen.
2. Overskriv aldrig en inputmodel. Alle ændringer skrives til en ny fil, fx model__v2.xml, i en arbejdsmappe.
3. Gæt ikke på XML-strukturen eller CLI-flag. Find det i eksempelfilerne og i --help, og skriv det ned i docs/.
4. Lav ét commit pr. fase med en beskrivende besked. Kør pytest før hvert commit.
5. Stop ved hvert CHECKPOINT: skriv et kort resumé (hvad er lavet, hvad skal Mikkel tage stilling til) og vent på svar.
6. Hvis noget er uklart eller en kommando fejler to gange, så stop og spørg i stedet for at bygge videre på en antagelse.
7. Hold værktøjernes svar korte: opsummer resultater (nøgletal, filstier) i stedet for at returnere rå tidsserier.

## Forberedelse (Mikkel, ca. 15 min)

Dette skal være på plads, før Claude Code starter, på en Windows-maskine med BSim installeret.

- [ ] Opret et tomt repo bsim-mcp (GitHub, privat) og klon det lokalt
- [ ] Læg 2–3 små eksempelmodeller i examples/ (gerne én simpel boks og én med flere zoner), plus en vejrfil hvis den kræves
- [ ] Notér den fulde sti til BSimCLI.exe
- [ ] Tjek at Python 3.11+ og uv er installeret (python --version, uv --version)
- [ ] Tjek at Claude Code kører i repo-mappen
- [ ] Hvis der findes et XSD-skema eller dokumentation af XML-formatet, så læg det i docs/reference/

## Faser

Faserne køres i rækkefølge. Tiderne er Claudes arbejdstid; Mikkels tid ligger kun i checkpoints (ca. 5–10 min hver).

### Fase 1 – Udforskning (ca. 30 min)

- Kør BSimCLI --help og eventuelle underkommandoer. Prøv en simulering af hver eksempelmodel.
- Analysér XML-strukturen i examples/: rod-element, zoner, overflader, konstruktioner, materialer, systemer og hvordan elementer refererer til hinanden (ID'er).
- Find ud af, hvor og i hvilket format resultaterne skrives.
- Leverance: docs/cli-contract.md (kommandoer, flag, exit codes, outputfiler) og docs/xml-structure.md (træstruktur, referencer, eksempler på XPath).
- **CHECKPOINT 1:** Mikkel retter fejl og misforståelser i de to dokumenter.

### Fase 2 – Plugin-skelet (ca. 30 min)

- Opret strukturen: .claude-plugin/plugin.json, .claude-plugin/marketplace.json, .mcp.json, server/ (Python-pakke bsim_mcp), skills/, tests/, pyproject.toml.
- .mcp.json starter serveren med uv run fra ${CLAUDE_PLUGIN_ROOT}. Stien til BSimCLI læses fra miljøvariablen BSIM_CLI_PATH.
- Et enkelt værktøj bsim_info returnerer BSimCLI-sti og version, så forbindelsen kan testes.
- Leverance: Serveren starter, og bsim_info virker via MCP Inspector eller Claude Code.

### Fase 3 – Adapter-lag (ca. 45 min)

- bsim_mcp/adapter/cli.py: kører BSimCLI med timeout, oversætter exit codes til tydelige fejl, finder outputfiler.
- bsim_mcp/adapter/model.py: indlæser XML med lxml, læser og sætter værdier, gemmer som ny fil og bevarer encoding og talformat.
- bsim_mcp/adapter/results.py: læser resultater og laver resuméer (min, maks, middel, timer over grænse, energisummer).
- Ingen anden del af koden må kende til CLI-flag eller XML-stier.
- Leverance: Unit-tests for alle tre moduler mod eksempelfilerne.

### Fase 4 – Læse-værktøjer (ca. 45 min)

- describe_model(path): kompakt overblik over zoner, areal, konstruktioner og systemer.
- xpath_query(path, xpath): generisk opslag, begrænset til fx 50 resultater.
- list_zones(path) og get_element(path, id).
- **CHECKPOINT 2:** Mikkel prøver describe_model på en rigtig model og vurderer, om overblikket giver mening fagligt.

### Fase 5 – Simulering og resultater (ca. 45 min)

- run_simulation(path): kører BSimCLI og returnerer status, køretid og stier til output.
- summarize_results(run_dir, variable?): nøgletal pr. zone.
- Lange kørsler: hvis en simulering tager over fx 60 s, så tilføj start_simulation + get_simulation_status i stedet for at blokere.

### Fase 6 – Skrive-værktøjer (ca. 45 min)

- set_value(path, xpath, value, output_path?): skriver altid til en ny fil og returnerer stien.
- Validering efter hver ændring: XSD hvis det findes, ellers et referencetjek (alle ID-referencer peger på noget, der findes).
- diff_models(a, b): viser forskellen mellem to modeller.
- **CHECKPOINT 3:** Mikkel tjekker, at en ændret model kan åbnes i BSim og giver forventet resultat.

### Fase 7 – Skill (ca. 20 min)

- skills/bsim-modelling/SKILL.md: hvornår værktøjerne bruges, typisk workflow (beskriv → ændr kopi → simulér → sammenlign), faldgruber i modellerne og relevante nøgletal (fx timer over 26 °C og 27 °C).
- Bygget på docs/xml-structure.md og Mikkels rettelser fra checkpoints.

### Fase 8 – Installation og test i Claude (ca. 20 min)

- Push repoet, tilføj marketplace i Claude Code (`/plugin marketplace add <repo>`) og installer pluginnet.
- Kontrakttests markeret med @pytest.mark.bsim, så de kun kører, hvor BSimCLI findes.
- README.md med installation, BSIM_CLI_PATH og værktøjsliste.
- **CHECKPOINT 4:** Mikkel installerer pluginnet i en frisk session og giver Claude en opgave fra ende til anden.

## Definition af færdig for dag 1

Dag 1 er en succes, når fase 1–5 er gennemført; fase 6–8 kan glide til dag 2.

- [ ] docs/cli-contract.md og docs/xml-structure.md er godkendt
- [ ] Pluginnet starter, og bsim_info svarer
- [ ] Claude kan beskrive en rigtig model med describe_model
- [ ] Claude kan køre en simulering og opsummere resultatet
- [ ] Alle tests er grønne, og hver fase har sit eget commit
- [ ] BSim-repoet er uændret
