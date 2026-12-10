# Plan for v0.5.1: IFC og plantegninger

2026-12-10. På grenen `v0.5.1`, så `main` og `v0.5.0` forbliver frosset til evalueringen.

1. `adapter/ifc.py`: læs IFC med IfcOpenShell. Rum, etager, åbninger med orientering og
   konstruktioner med U-værdi og lag. Værdier fra Qto/Pset, ellers geometri, og altid med kilde.
2. `adapter/drawings.py`: PDF og billeder. Sider som PNG, tekstlag, målestok og rumetiketter.
3. Værktøjer: `read_ifc`, `ifc_spaces`, `ifc_element`, `compare_ifc` og `read_drawing`. MCP-svaret
   på `read_drawing` har billederne med.
4. Tests mod en IFC4-testbygning og en vektor-PDF, som laves i testene. Skill, README og
   `docs/ifc-drawings.md`.

Ikke med: RVT og DWG (lukkede formater) og opbygning af geometri ud fra IFC.
