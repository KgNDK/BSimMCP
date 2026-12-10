# Fejlkatalog mod check_model

Lavet af `tools/inject_faults.py --map`: hver fejl indsættes alene, og `check_model` køres før og efter. *Fanges* betyder, at et nyt fund peger på fejlens zone og felt (samme matchning som scoringen). *Nye tjek* er de tjek, der giver nye fund, også når de ikke peger på feltet.

| Fejl | Model | Zone | Felt | Fanges af reglerne | Nye tjek |
|---|---|---|---|---|---|
| F01 | office2 | ThermalZone246 | HEATING_CTRL/set_point | ja | udluftningssætpunkt, varmesætpunkt |
| F02 | office2 | ThermalZone246 | VENTING_CTRL/set_point | ja | udluftningssætpunkt |
| F03 | office2 | ThermalZone246 | LIGHTING/general | ja | belysning |
| F04 | office2 | ThermalZone246 | HEATING/max_power | nej (kræver skøn) | - |
| F05 | office2 | ThermalZone246 | VENTING/max_air_change | nej (kræver skøn) | - |
| F06 | office2 | ThermalZone246 | SYSTEM/active, LIGHTING | ja | belysning, inaktivt system |
| F07 | office2 | ThermalZone246 | HEATING, SYSTEM/heating | ja | opvarmning |
| F08 | office2 | ThermalZone246 | LIGHTING, SYSTEM/Lighting2 | ja | belysning |

6 af 8 fejl fanges af reglerne; 2 kræver agentens skøn.

## De 19 tjek i checks.py

| Tjek | Fejl, der udløser det |
|---|---|
| areal | - |
| inaktivt system | F06 |
| tidsdefinition | - |
| personer | - |
| varme pr. person | - |
| brugstid | - |
| udstyr | - |
| belysning | F03, F06, F08 |
| ventilation | - |
| infiltration | - |
| opvarmning | F07 |
| varmesætpunkt | F01 |
| udluftningssætpunkt | F01, F02 |
| kølingssætpunkt | - |
| udluftning | - |
| vejrfil | - |
| placering | - |
| CO₂ ude | - |
| periode | - |
