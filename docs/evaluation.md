# Evaluering af pluginet

Fra v0.5.0. Formålet er at måle reproducerbart, hvad en agent med pluginet finder i en
fejlbehæftet model, sammenlignet med en agent uden pluginet og med reglerne i `check_model`
alene. Målene er:

- fund sammenlignet med facit (TP, FP, FN, præcision, genkaldelse og F1)
- tid
- antal værktøjskald
- tokens og omkostning

Fremgangsmåden er:

```powershell
uv run python tools/inject_faults.py           # fejlbehæftede modeller + facit -> eval/models/
uv run python tools/inject_faults.py --verify  # samme bytes som manifest.json?
uv run python tools/inject_faults.py --map     # hvilke fejl fanger reglerne -> eval/mapping.md
uv run python tools/eval_harness.py --reps 5 --model opus
```

## 1. Fejlkatalog og facit (`eval/faults.json`)

Én fil med modeller, fejl og varianter:

- `models.<navn>`:
  - `source`: sti til grundmodellen, relativt til kataloget
  - `room_types`: rumtyper pr. zone, som også gives agenten i prompten
  - `known_findings`: fund, der allerede gælder grundmodellen, med `zone` og `fields`. De tæller hverken som rigtige eller forkerte.
- `faults[]`:
  - `id`, `model` og `zone` (`null` for hele modellen)
  - `operation`:
    - `set_value` med `xpath` og `value`
    - `copy_object` med `object`, `changes`, `attach_to` og `deep`
    - `remove_object` med `object` og `cascade`
  - `expected`: `fields` er de felter, et fund skal pege på (et af dem); `problem` er en kort beskrivelse.
- `variants[]`: `id`, `model` og de fejl, der indsættes sammen, i rækkefølge.

`tools/inject_faults.py` indsætter fejlene med serverens egne funktioner (`set_value`,
`copy_object`, `remove_object`). En fejl er altså en ændring, en bruger af pluginet kunne lave,
og hver ændring valideres og sammenlignes med inputtet, som værktøjerne altid gør. Pr. variant
skrives:

- modellen (`<variant>.<ext>`, med databasen ved siden af)
- `<variant>.facit.json`, med zonens rum som alias, så et fund på rummet også tæller
- en linje i `manifest.json` med SHA-256. `--verify` laver alt igen og sammenligner.

Det nuværende katalog er et **eksempel på Office2**, så værktøjskæden kan afprøves. Office2 har
selv fejl, som står under `known_findings`. Det endelige katalog skal laves på jeres egne
modeller og godkendes fagligt.

**Hold kataloget fri af:**

- **Vinduesopbygninger:** Kataloget blev lavet, da glasmaterialet ikke kunne læses fra Jet
  3-databaser. Det kan det nu via Jet-driveren (`docs/windows.md`), så vinduesopbygninger kan tages
  med, når kataloget udvides. `WINDOOR`-felter som areal og skygge kan bruges.
- **Perioder over et kalenderår:** Simuleringer kan kun dække ét kalenderår.

### Kortlægning mod reglerne

`--map` indsætter hver fejl alene og kører `check_model` før og efter. `eval/mapping.md` viser:

- hvilke fejl reglerne fanger (et nyt fund på fejlens zone og felt)
- hvilke tjek der giver nye fund
- hvilke af de 19 tjek i `checks.py` kataloget rammer

Brug den til at sikre en blanding af fejl, reglerne fanger, og fejl, der kræver agentens skøn.

## 2. Fast format for fund

Opgaveteksten og formatet ligger i `server/bsim_mcp/findings.py`. Harnessen og MCP-prompten
`fejlfind` bruger samme tekst. Den nævner ingen værktøjer, så den virker både med og uden
pluginet. Agenten afslutter med:

```
<fund>
{"fund": [{"zone": "ThermalZone246", "felt": "HEATING_CTRL/set_point", "problem": "..."}]}
</fund>
```

`felt` har samme form som `ret` i `check_model` (objekttype/felt). Er der flere `<fund>`-blokke,
bruges den sidste. Mangler blokken, eller er den ikke gyldig JSON, er kørslen gyldig, men fundene
er ugyldige: alle fejl tæller som ikke fundet, og `parse_error` siger hvorfor.

## 3. Scoring (`tools/evallib.py`, `tools/eval_score.py`)

Et fund og en fejl hører sammen, når to ting er opfyldt:

- **Zonen** er fejlens zone eller et af dens rum. `null` passer kun med `null`.
- **Feltet** indeholder alle ord fra et af fejlens accepterede felter (store og små bogstaver
  ignoreres). `HEATING_CTRL HeatingCtrl578 set_point` passer altså med `HEATING_CTRL/set_point`.

Fund og fejl parres én til én med en maksimal matchning:

| Udfald | Betyder |
|---|---|
| `tp` | parret med en fejl |
| `dublet` | passer med en fejl, der allerede er fundet |
| `kendt` | passer med et kendt fund i grundmodellen |
| `fp` | alt andet |

Præcision er `tp / (tp + fp)`, og genkaldelse er `tp / antal fejl`. `score.json` har vurderingen af
hvert fund, så matchningen kan efterprøves i hånden.

Matchningen er bevidst simpel og ser kun på zone og felt. Et fund med rigtigt felt, men forkert
begrundelse, tæller som rigtigt. Gennemgå derfor `fp` og en stikprøve af `tp` i hånden.

## 4. Betingelser og harness (`tools/eval_harness.py`)

| Betingelse | Hvad agenten har |
|---|---|
| `mcp` | Claude Code headless med kun dette plugin: MCP-serveren (med log) og dens skills + Read, Grep, Glob |
| `xml` | Samme klient og prompt uden MCP-servere og plugin: kun Read, Grep, Glob på en kopi af modelfilen |
| `regler` | `check_model` alene, uden LLM. Dens `fejl` og `advarsel` i fundformatet (deterministisk) |

Forskellen mellem `regler` og `mcp` er det, LLM'en bidrager med ud over reglerne. Forskellen
mellem `xml` og `mcp` er det, pluginet bidrager med.

### Isolation

Isolationen er kontrolleret på `system/init` i transskriptet:

- `--setting-sources project` udelader brugerens egne plugins og indstillinger. Kørselsmappen har
  ingen projektindstillinger.
- `--strict-mcp-config` udelader alle andre MCP-servere, også claude.ai-connectorer.
- Pluginets server startes fra `--mcp-config` med samme kommando som `.mcp.json` og med
  `BSIM_MCP_LOG` sat. Skills kommer fra `--plugin-dir`.
- `--tools Read,Grep,Glob` gælder i begge betingelser. Ingen Bash, så agenten ikke selv kan køre
  BSimCLI eller Python.
- `--allowedTools mcp__bsim` tillader pluginets værktøjer uden spørgsmål.
- `--no-session-persistence`.

Brug `--model` (og evt. `--effort`) for at låse modellen. Hver session får en ny kørselsmappe, så
der ikke er noget med fra en tidligere session.

### Pr. kørsel

`eval/runs/<start>/<variant>/<betingelse>/rep<n>/` indeholder:

| Fil | Indhold |
|---|---|
| `model/` | modellen og databasen (agentens arbejdskopi) |
| `prompt.txt`, `command.json` | det, der blev kørt |
| `transcript.jsonl` | hele sessionen (stream-json) |
| `tools.jsonl` | serverens log (kun `mcp`) |
| `result.txt`, `fund.json`, `score.json` | svar, fund og score |
| `meta.json` | se nedenfor |

`meta.json` indeholder:

- tid (væg og API)
- tokens (input, output, cache læst/skrevet) og omkostning
- antal ture og værktøjskald pr. værktøj
- MCP-kald, -tid og -fejl fra loggen
- versioner: bsim-mcp, git-commit og om arbejdstræet var ændret, BSim og Claude Code
- modellens SHA-256

`summary.csv` (semikolon, UTF-8) har én linje pr. kørsel. `--summarize <mappe>` bygger den igen.

### NAN_RESULTS

BSimCLI skriver tilfældigt `nan`-resultater i 1–4 % af kørslerne. Det håndteres to steder:

- `run_simulation` kører selv igen op til to gange fra v0.5.0.
- Ender en simulering alligevel med NAN_RESULTS i loggen, kører harnessen hele sessionen igen
  (`--nan-retries`, standard 1). Hvis det sker igen, markeres kørslen `valid_run = false`, så det
  ikke tælles som en agentfejl.

## 5. Sessionslog (`BSIM_MCP_LOG`)

Når miljøvariablen er sat, skriver serveren én JSONL-linje pr. værktøjskald. Variablen kan være en
`.jsonl`-fil eller en mappe (én fil pr. serverproces). Linjen har disse felter:

| Felt | Indhold |
|---|---|
| `ts` | starttidspunkt |
| `session` | proces-id + starttid |
| `version` | serverens version |
| `tool`, `args` | værktøj og argumenter (lange værdier afkortes til 2000 tegn) |
| `seconds` | varighed |
| `ok`, `error` | udfald |
| `status` | for kørsler |
| `result_chars` | svarets længde i tegn, et groft mål for tokens |

Uden variablen logges intet. Loggen kan aldrig få et kald til at fejle.

Serveren kan ikke se tokens og omkostning. De kommer fra klientens `result`-hændelse i
transskriptet (`total_cost_usd` og `usage`).

## 6. Frys versionen før evalueringen

1. Kør hele testsuiten med BSimCLI (`uv run pytest` med `BSIM_CLI_PATH` sat) og få den grøn.
2. Byg modellerne, og tjek dem med `inject_faults.py --verify`.
3. Evaluér fra et tag (her `v0.5.0`) med et rent arbejdstræ. `meta.json` noterer commit og
   `git_dirty`.
4. Videreudvikling sker på en anden gren, indtil evalueringen er kørt.
5. Notér BSim-versionen: 8.26.12.1 (står også i `meta.json` og i kataloget).
