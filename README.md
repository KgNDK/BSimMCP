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
| `describe_model` | Kompakt overblik: periode, options, zoner (areal, volumen, systemer), konstruktioner efter placering, resultatlister |
| `list_zones` | Zoner med rum, nabo-rum og alle systemer |
| `get_element` | Ét objekt med alle felter, slået op på reference (`#9`) eller navn |
| `xpath_query` | Generisk XPath-opslag (maks. 50 resultater) |
| `set_value` | Ændrer felter i en **kopi** (`model__v2.xml`); inputmodellen røres aldrig. Den nye fil valideres og sammenlignes med originalen |
| `validate_model` | Referencer og feltlister er konsistente |
| `diff_models` | Forskellen mellem to modeller (ændrede felter, tilføjede/fjernede objekter) |
| `list_result_variables` | De resultatvariabler BSim kan skrive (ude, zone, konstruktion, vindue), og modellens objekt-id'er |
| `run_simulation` | Simulerer en kopi i `runs/` ved siden af modellen. Valgfrit med `params`, `options` og `variables`. Lange kørsler fortsætter i baggrunden |
| `get_simulation_status` | Status for en kørsel (RUNNING, OK eller fejl med årsag) |
| `results_series` | Kompakte serier til grafer: pr. måned, pr. dag, typisk døgn, varighedskurve eller op til to ugers timer |
| `export_results` | Skriver timeværdierne som en ren CSV i kørselsmappen (til Excel og egne scripts) |
| `check_model` | Tjekker indstillinger pr. zone mod branchevejledningerne for indeklima (nybyggeri/renovering og skoler) og finder åbenlyse modelfejl |
| `check_results` | Overtemperatur (TopMean) og CO₂ i brugstiden mod vejledningernes grænser |
| `summarize_results` | Nøgletal pr. zone: min/maks/middel, timer over 26/27 °C og kWh |

Den fulde installationsvejledning kommer i fase 8 (se `PLAN.md`).

## Udvikling

```powershell
uv sync
uv run pytest            # tests mærket @pytest.mark.bsim springes over uden BSIM_CLI_PATH
```

## Skills

- `bsim-resultater`: Præsenterer nøgletal, overtemperatur, energi og sammenligning af varianter i klare tabeller med dansk talformat og faglige forbehold.
- `bsim-tjek`: Tjek mod branchevejledningerne: spørger om rumtyper, kører `check_model`/`check_results` og præsenterer fejl og advarsler med kilde og BSim-felt.
- `bsim-grafer`: Vælger graftype efter spørgsmålet (månedssøjler, varighedskurve, typisk døgn, …), henter data med `results_series` og tegner grafen.
