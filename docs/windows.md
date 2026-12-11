# Vinduer og døre: typer fra databasen

`search_windows` og `set_window` (adapter: `server/bsim_mcp/adapter/windows.py`). Alt er læst i
BSim's kildekode (kun læst) og kontrolleret mod værdier, BSim selv har gemt.

## Sådan bygger BSim et vindue

- Et `WINDOOR` peger med `of_type` på et `COMPLETION_ELEMENT`. Det har kun sfb og navn. Lagene
  henter BSimCLI fra databasen efter sfb, ligesom for vægge (`BSimCLI/ModelRunner.cpp`
  `ImportFromDB`, `DISDB5/EXPORT.CPP:274-366`).
- Et lag, hvis materiale-sfb begynder med `a`, er en rude (`glazing_material`). Alle andre er
  karm eller panel (`frame_material`). Et lag, hvis materiale mangler i `material`, udelades.
- `CompletionElement::CalcResistAndThick` (`DISMDL/COMP2.cpp:366-416`) læser lagene i rækkefølge:

  | Lag | Værdi | Lagets `thickness` betyder |
  |---|---|---|
  | rude | `ug` = `cnt_r_value` (midter-U) | ψ for rudekanten, W/mK |
  | første karmlag | `ur` = karmens U | karmbredde `df`, m |
  | senere karmlag (når `ur` > 0) | `uf` = panelets U | panelandel `pct`, % af arealet inden for karmen |

- `Windoor::CalcGeom` (`DISMDL/ENCL.cpp:714-786`): fladen krympes indad med `df`. Karmareal =
  fladens areal minus det krympede. Glaskantens længde `lg` = det krympede polygons omkreds (uden
  karm: fladens egen). Panel = `pct`/100 · (A − karm). Glas = A − panel − karm. Felterne
  `frame_area`, `panel_area` og `round` på WINDOOR erstatter karm, panel og `lg`, når de ikke er 0.
- `Construction::CalcUValue` (`DISMDL/ENCL.cpp:227`):
  U = (A_glas·ug + lg·ψ + A_karm·ur + A_panel·uf) / A. Overfladerne tæller ikke for vinduer.
- Sol: rudens A-kurve a0..a3 i indfaldsvinklen i grader (`TSBI5/WindoorTransm.cpp` `ACurveTau`).
  Ved vinkelret indfald er den a0, altså g-værdien. Lystransmittansen står i kolonnen med det
  misvisende navn `lin_therm_resist` (`EXPORT.CPP:304` `LightTransm`).

## Kontrol

- U for 18 af de 20 vinduer i `examples/Office2.disxml` regnes præcis som det, BSim har gemt
  (`tests/test_windows.py`). De to sidste (Dør, Gangvindue) har fået en anden type bagefter uden
  at BSim har regnet U om.
- `BSimCLI --resave` regner **ikke** vinduers U om, den skriver bare det, der står i filen.
  Simuleringen gør (`ImportFromDB` kalder `CalcUValue` for alle konstruktioner). Det U, som
  `set_window` skriver, er derfor til visning og `check_model`. Simuleringen bruger sit eget.
- `glazing_material` i `BSim2011.disdb` (Jet 4) er læst række for række med access-parser og med
  Microsofts 32-bit Jet ODBC-driver: alle 37 rækker er ens. I `SBIDATA.disdb` (Jet 3) læses
  tabellen som tomme rækker. Så afviser værktøjerne med en besked om at bruge en nyere database.

## Kendte fælder i BSim2011.disdb

- **31.01.12 "LavE i træramme"** peger på ruden `a22`, som ikke findes i databasen. BSim ville
  regne den uden rude. `search_windows` viser den med `problems`, og `set_window` afviser den.
- **31.01.14 "SuperLavE-Kr i Alu/træ"** har karmbredde 0. Hele hullet bliver glas. U bliver lav
  (kun rude + ψ), men solindfaldet stiger, fordi der er langt mere glas end med en træramme.
  I `office2_ren` gav skiftet fra "Door with glazing" 983 timer over 26 °C mod 1 før.
