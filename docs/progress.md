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
