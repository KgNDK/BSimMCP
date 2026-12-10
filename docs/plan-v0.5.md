# Plan for v0.5: grundlag for evaluering

2026-12-10. Bygger videre på v0.4.0. Reglerne fra `PLAN.md` gælder stadig: kun dette repo, aldrig
overskrive en inputmodel, ét commit pr. fase med pytest før.

Formålet er at kunne måle pluginet reproducerbart: fejlbehæftede modeller laves ud fra et katalog,
agenten kører headless i en ny session pr. gentagelse, og dens fund scores automatisk mod facit.
Tid og antal værktøjskald kommer fra serverens log. Tokens og omkostning kommer fra klienten.

Alt evalueringsværktøj ligger i `tools/` (scripts) og `eval/` (katalog, prompt, resultater).
Serveren ændres kun på to punkter: loggen og genforsøg ved NAN_RESULTS.

## Fase 1: sessionslog

- `tool()`-wrapperen i `server.py` skriver én JSONL-linje pr. kald, når miljøvariablen
  `BSIM_MCP_LOG` er sat (en fil, eller en mappe, hvor der laves én fil pr. serverproces). Uden
  variablen logges der intet, som i dag.
- Linjen indeholder: `ts` (start, ISO), `session` (proces-id + starttid), `tool`, `args`,
  `seconds`, `ok`, `error` (kort) og `result_chars` (svarets længde som tegn, en grov
  størrelse for tokens).
- Logningen må aldrig få et kald til at fejle. Python-funktionerne logger ikke; kun MCP-laget.

## Fase 2: genforsøg ved NAN_RESULTS i run_simulation

- `cli.start(..., nan_retries=2)`: en kørsel, hvor BSimCLI giver `nan`, køres igen i samme mappe
  (op til to gange) med en note i svaret. Variationer har deres egne genforsøg og sender
  `nan_retries=0`.
- Harnessen markerer desuden en kørsel som ugyldig, hvis loggen alligevel ender med
  NAN_RESULTS, så det ikke tælles som en agentfejl.

## Fase 3: fejlkatalog og indsættelse

- `eval/faults.json`: modeller (kilde, rumtyper, kendte fund i grundmodellen), fejl (id, model,
  zone, felt, operation, ny værdi, forventet fund, kategori) og varianter (hvilke fejl der
  indsættes sammen).
- `tools/inject_faults.py`: laver de fejlbehæftede modeller med serverens egne funktioner
  (`set_value`, `copy_object`, `remove_object`), skriver `eval/models/<variant>.<ext>` og
  `facit.json` og kontrollerer, at resultatet er det samme hver gang (SHA-256).
- `--map`: indsætter hver fejl alene, kører `check_model` før og efter og skriver i
  `eval/mapping.md`, hvilke fejl reglerne fanger, og med hvilket tjek.
- Kataloget undgår vinduesopbygninger (glasmaterialet læses forkert fra Jet 3-databaser) og
  perioder over et kalenderår.

## Fase 4: fast format for fund og scoring

- Agentens svar slutter med en JSON-blok mellem `<fund>` og `</fund>`:
  `{"fund": [{"zone": "...", "felt": "HEATING_CTRL/set_point", "problem": "..."}]}`. `felt` er
  samme form som `ret` i `check_model`. `zone` er `null` for fund i opsætningen.
- MCP-prompten `fejlfind` og harnessens prompt beder om formatet.
- `tools/eval_score.py`: et fund matcher en fejl, når zonen er den samme, og feltet matcher en af
  fejlens accepterede felter (objekttype + feltnavn, uden store/små bogstaver). Fund, der svarer
  til kendte fund i grundmodellen, tæller hverken som rigtige eller forkerte. Giver TP, FP, FN,
  præcision, genkaldelse og F1 pr. kørsel.

## Fase 5: testharness

- `tools/eval_harness.py --variants ... --reps N --conditions mcp,xml,regler`:
  - `mcp`: ny headless Claude Code-session (`claude -p --output-format stream-json`) med kun
    dette plugin (`--plugin-dir`, `--strict-mcp-config`) og `BSIM_MCP_LOG` sat.
  - `xml`: samme klient og prompt, ingen MCP-servere, kun læseværktøjerne (Read, Grep, Glob) og en
    kopi af XML-filen.
  - `regler`: `check_model` alene, uden LLM; fundene oversættes til samme format.
- Én mappe pr. kørsel: `eval/runs/<dato>/<variant>/<betingelse>/rep<n>/` med prompt, model,
  transskript (`transcript.jsonl`), serverlog (`tools.jsonl`), fund (`fund.json`), score
  (`score.json`) og `meta.json` (tokens, omkostning, varighed, antal tur, version, BSim-version).
- `summary.csv` samler alle kørsler. `--dry-run` viser kommandoerne uden at starte noget.

## Fase 6: version 0.5.0 og frysning

- README, `docs/evaluation.md` (fremgangsmåde, betingelser, kendte begrænsninger) og
  `docs/progress.md`.
- Hele testsuiten grøn med BSimCLI 8.26.12.1. Tag `v0.5.0`. Videre udvikling sker på en anden
  gren, indtil evalueringen er kørt.

**CHECKPOINT efter fase 3:** Mikkel godkender fejlkataloget (indholdet er fagligt).
