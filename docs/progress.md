# Fremdrift

## 2026-12-09

### Forberedelse
- PLAN.md gemt fra den indsatte plan.
- BSimCLI: `C:\Program Files (x86)\BUILD\BSim\BSim 8.26.12.1\BSimCLI.exe` (valgt af Mikkel).
- Python: `python` findes ikke på PATH. uv har CPython 3.14.6, og den bruges via `uv run`.
- Eksempler (efter aftale **kopieret** fra BSim-repoet. Kun læsning der, ingen ændringer):
  - `examples/Office2.disxml` (1 zone, 6 rum, med systemer) fra `Tests/Models/Office2`
  - `examples/Testroom.disxml` (2 zoner, ingen systemer) fra `Tests/Models/Testroom`
  - `examples/SBIDATA.disdb`, som modellerne refererer til, fra `.testmodels/`
  - Vejrfil: ikke kopieret. BSimCLI finder selv `Danmark.dry` i installationens `Climate\`.
- BSim-repoet: HEAD `ac97268`. `git status` viser 3 utrackede `.scratch/`-mapper, som fandtes før start. Uændret efter fase 1.

### Fase 1 – Udforskning ✅ (venter på CHECKPOINT 1)
- BSimCLI har ingen `--help`. Flag og exit codes er dokumenteret ud fra kildekoden og verificeret ved kørsler.
- Begge eksempler simulerer med exit 0 på 1–2 s.
- Leverancer: `docs/cli-contract.md`, `docs/xml-structure.md`.
- Ingen tests endnu (der er ingen kode i fase 1), så pytest er ikke kørt før dette commit.

### CHECKPOINT 1 – Mikkels svar
- Zoner er kun THERMAL_ZONE. Gulvareal regnes fra geometrien. Nettovolumen er den indre skal. `u_value` er read-only (den ændres via opbygningen i databasen).
- Resultater "kommer som .txt-fil". **Åbent:** BSimCLI 8.26.12.1 skriver ingen .txt, kun `--results`-TSV samt `.g97`/`.s97`. GUI'en skriver .txt-filer pr. zone fra balancesiden (`DISVIEW/Ts5Prop.cpp` `CBalancePage::DumpLog`). Mikkel er spurgt, hvilken fil der menes.
- **Afklaret:** .txt-filen er `--results`-filen. Mikkel leverede BSim's brugervejledning til BSimCLI (`docs/reference/bsimcli-brugervejledning.md`). Resultatlister (`PARAMS`) kan sættes ind i modellen og vælges med `--params`. Begge dokumenter er opdateret.
- CHECKPOINT 1 godkendt.

### Fase 2 – Plugin-skelet ✅
- Struktur: `.claude-plugin/plugin.json` + `marketplace.json`, `.mcp.json`, `pyproject.toml`, `server/bsim_mcp/` (`server.py`, `adapter/cli.py`), `skills/bsim-modelling/`, `tests/`.
- `.mcp.json` starter `uv run --quiet --project ${CLAUDE_PLUGIN_ROOT} bsim-mcp`. Serveren arver `BSIM_CLI_PATH` fra miljøet.
- **Afvigelse fra planen:** mcp-SDK'en er nu 2.x, hvor FastMCP hedder `MCPServer` (`mcp.server.mcpserver`). API'et er det samme. Afhængigheden er pinnet til `mcp>=2.3,<3`.
- `bsim_info` returnerer stien og BSim-versionen. BSimCLI.exe har ingen versionsressource, så versionen læses fra `BSim.exe` i samme mappe (8.26.12.1).
- Verificeret: pytest 7/7 med BSimCLI og 6 + 1 skip uden. Et stdio-kald præcis som `.mcp.json` gav `tools: ['bsim_info']` og `bsim_version 8.26.12.1`. `claude plugin validate`: passed.
- Mangler hos Mikkel: `BSIM_CLI_PATH` er ikke sat som brugervariabel endnu (`setx`, se README).
