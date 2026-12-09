# Plan for v0.4: resten af MCP-protokollen

2026-12-09. Bygger videre på v0.3.1. Reglerne fra `PLAN.md` gælder stadig: kun dette repo, aldrig
overskrive en inputmodel, ét commit pr. fase med pytest før, stop ved CHECKPOINT.

Udgangspunkt: serveren bruger kun værktøjer. Undersøgt i SDK'et `mcp` 2.3.0 (`.venv/.../mcp/`):

- En fejl bliver kun til `isError: true`, når værktøjet rejser `ToolError`. I dag returneres
  `{"ok": false}` som et almindeligt resultat (`is_error: False`, set med en in-memory-klient).
- `MCPServer("bsim")` har ingen `version`, `title` eller `instructions` (serverInfo version = "").
- Synkrone værktøjer køres med `anyio.to_thread.run_sync`, så en annullering fra klienten
  stopper ikke BSimCLI.
- `ctx.report_progress(progress, total, message)` sender progress, når klienten har givet et
  progress-token.
- Elicitation: i protokol 2026-07-28 kan serveren ikke sende `elicitation/create` midt i et kald
  (`NoBackChannelError`). SDK'ets `Annotated[T | None, Resolve(fn)]` med `Elicit(...)` virker i
  både 2025-11-25 og 2026-07-28. Kan klienten ikke spørge, returnerer resolveren `None`.
  Et nej afbryder kaldet (verificeret med prototype).
- Strukturerede svar: `-> dict` afvises, `-> dict[str, Any]` giver et åbent outputskema og
  `structuredContent`. En `TypedDict` giver et præcist skema, men fjerner felter, der ikke er
  beskrevet.
- Logging-notifikationer er forældede fra 2026-07-28 (SEP-2577) og bruges ikke.

Princip: Python-funktionerne i `server.py` beholder deres signatur og svar (`{"ok": ...}`), så
testene og `report.py` virker uændret. MCP-laget lægges ovenpå i en registreringsfunktion.

## Fase 1: registrering, annotations, serverbeskrivelse og fejl (punkt 1, 2, 3, 11)

- `server/bsim_mcp/mcp_layer.py` (eller i `server.py`): `tool(kind, title)` i stedet for
  `@mcp.tool()`. `kind` er `read`, `write` (skriver nye filer, aldrig input), `run` (starter
  BSimCLI) eller `delete`. Giver `ToolAnnotations` (`readOnlyHint`, `destructiveHint`,
  `idempotentHint`, `openWorldHint=False`) og en dansk titel.
- Den registrerede version rejser `ToolError(error + øvrige felter)`, når svaret er
  `ok: false`. Funktionen selv returnerer stadig ordbogen.
- `MCPServer("bsim", title="BSim", version=<pakkeversion>, instructions=...)`. Instruktionerne
  er en kort udgave af arbejdsgangen fra skills til klienter uden skills.
- `tests/test_protocol.py`: in-memory-klient (`mcp.client.Client(server.mcp)`) i både `auto`
  (2026-07-28) og `legacy` (2025-11-25). Den tjekker:
  - at alle værktøjer har titel og annotations
  - at alle læseværktøjer er `readOnlyHint`
  - at en fejl giver `is_error`
  - serverInfo og instruktioner
  - at skemaerne kan serialiseres

## Fase 2: stop og fremdrift (punkt 4, 5)

- `cli`: kørsler kan stoppes (`cancel(run_dir)` dræber BSimCLI og skriver status `CANCELLED`).
  Variationer og søgninger får et stop-flag. Kørende modeller dræbes, ventende starter ikke, og
  stoppede modeller får status `CANCELLED`, så `run_variation` kan fortsætte senere.
- Nyt værktøj `stop(folder)`: stopper en kørsel, variation eller søgning (genkendt på
  markørfilen).
- MCP-versionerne af `run_simulation`, `run_variation` (med `wait_seconds`) og `find_value`
  (med `wait_seconds`) bliver async, mens de venter:
  - De sender progress: sekunder for en kørsel, modeller færdige af i alt for en variation og
    runder for en søgning.
  - Annullerer klienten kaldet, stoppes kørslen.

## Fase 3: prompts og completions (punkt 6, 9)

- Prompts (slash-kommandoer i Claude Code):

  | Prompt | Indhold |
  |---|---|
  | `tjek` | model + rumtyper |
  | `rapport` | kørsel + rumtyper |
  | `sammenlign` | to modeller eller kørsler |
  | `variation` | model + parametre i fri tekst |
  | `oprydning` | mappe |

- Completions for promptargumenter: rumtyper og klasser fra `guidelines`, modelstier
  (`.xml`/`.disxml`/`.bsimxml`) og kørselsmapper ud fra det, der er skrevet, samt vejrfiler.

## Fase 4: resources (punkt 7)

- Faste ressourcer:
  - `bsim://docs/<navn>`: dokumentationen
  - `bsim://guidelines`: rumtyper og grænser
  - `bsim://variables`: katalog over resultatvariabler
  - `bsim://weather`: vejrfiler
- Skabeloner: `bsim://model/{+path}` (overblik som `describe_model`) og `bsim://run/{+run_dir}`
  (nøgletal). Stierne er fritaget for SDK'ets tjek af absolutte stier, men kun eksisterende
  modelfiler og kørselsmapper læses. Al læsning er kun læsning.

## Fase 5: elicitation (punkt 8)

- `clean_runs(dry_run=False)`: serveren viser selv, hvad der slettes, og spørger brugeren.
  Et nej afbryder. Kan klienten ikke spørge, gælder dagens regel (prøvevisning først).

## Fase 6: strukturerede svar (punkt 10)

- Alle værktøjer får `structuredContent` (åbent skema, `dict[str, Any]`).
- De mest brugte svar får præcise skemaer med de faste felter og `additionalProperties`:
  `bsim_info`, `list_zones`, `get_simulation_status`, `summarize_results`,
  `get_variation_status`, `find_value_status` og `list_runs`. Felter, der ikke er beskrevet,
  må ikke forsvinde. Det testes mod rigtige svar.

**CHECKPOINT A efter fase 2. CHECKPOINT B efter fase 6, før v0.4.0.**

## Ikke med

- Login (auth) og HTTP-transport: serveren kører lokalt via stdio.
- Logging-notifikationer: forældede i protokollen.
- Distribution uden for Claude Code (`.mcpb`, `uvx`): punkt 12 på listen, en senere version.
