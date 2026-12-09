# bsim-plugin

Claude-plugin med en MCP-server, der kan læse, ændre og simulere BSim-modeller via BSimCLI. Kører kun på Windows og kræver en lokal BSim-installation.

## Opsætning

1. Installér [uv](https://docs.astral.sh/uv/).
2. Sæt miljøvariablen `BSIM_CLI_PATH` til den fulde sti til `BSimCLI.exe`, fx

   ```powershell
   setx BSIM_CLI_PATH "C:\Program Files (x86)\BUILD\BSim\BSim 8.26.12.1\BSimCLI.exe"
   ```

   Start Claude Code igen bagefter, så den får variablen med.

## Værktøjer

| Værktøj | Formål |
|---|---|
| `bsim_info` | Viser BSimCLI-stien og BSim-versionen, så forbindelsen kan testes |

Den fulde installationsvejledning kommer i fase 8 (se `PLAN.md`).

## Udvikling

```powershell
uv sync
uv run pytest            # tests mærket @pytest.mark.bsim springes over uden BSIM_CLI_PATH
```
