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

- U for alle 20 vinduer i `examples/Office2.disxml` regnes præcis som det, BSim har gemt, med
  modellens egen database SBIDATA (`tests/test_windows.py`). Med BSim2011.disdb passer 18. (Rettet
  2026-12-14: før stod her, at Dør og Gangvindue havde fået en anden type uden at blive regnet om.
  De passer, når rudedata læses fra SBIDATA.)
- `BSimCLI --resave` regner **ikke** vinduers U om, den skriver bare det, der står i filen.
  Simuleringen gør (`ImportFromDB` kalder `CalcUValue` for alle konstruktioner). Det U, som
  `set_window` skriver, er derfor til visning og `check_model`. Simuleringen bruger sit eget.
- `glazing_material` i `BSim2011.disdb` (Jet 4) er læst række for række med access-parser og med
  Microsofts 32-bit Jet ODBC-driver: alle 37 rækker er ens. I `SBIDATA.disdb` (Jet 3) læser
  access-parser tabellen som tomme rækker. Så læses den i stedet med Jet 4.0 OLE DB i 32-bit
  PowerShell (`adapter/dbwrite.ps1`, mode read). Kun hvor den driver mangler, afvises databasen.

## Nye vinduestyper: make_window

- Skrives som `make_construction` (en kopi af databasen ved siden af den nye model, eller med
  `in_place` modellens egen database efter backup). Rækker: `building_element` og `layer` i den
  rækkefølge, `CalcResistAndThick` læser: rude (tykkelse = ψ), karm (tykkelse = bredde i m) og evt.
  panel (tykkelse = % af arealet inden for karmen). Et panel kræver en karm med U > 0, ellers læser
  BSim panelet som karm.
- Nye materialer: `material` + `glazing_material` (`cnt_r_value` = Ug, `lin_therm_resist` = LT,
  `a0` = g, `a1`-`a3` = 0 som for alle ruder i BSim's databaser) eller `frame_material` (`u_value`).
  En rudes sfb skal begynde med `a` (`aMCP.G001`), en karms må ikke (`MCP.F001`), fordi BSim skelner
  på første bogstav (`EXPORT.CPP`). `glazing_material_ex`/`_st` (vinkeltabeller) bruges ikke.
- **Verificeret med BSimCLI 8.26.12.1 (2026-12-14):** 31.01.10 bygget som ny type (ny rude med Ug
  2,1, g 0,71, LT 0,75, ψ 0,06, karm b3 150 mm og panel c0 50 %) på Office2's 18 vinduer giver præcis
  samme resultat som originalen (qSunRad 348,8 kWh, varme 2351,3 kWh, Top max 27,61 °C) og samme U.
  Med g 0,25 falder solindfaldet i forhold til g (245,7 kWh = 697,1 · 0,25/0,71 uden panel).
- **Fælde:** 31.01.10 i SBIDATA har et 50 % træpanel (`c0`). En ny type uden panel giver dobbelt så
  meget glas og dobbelt så meget sol ind.

## Kendte fælder i BSim2011.disdb

- **31.01.12 "LavE i træramme"** peger på ruden `a22`, som ikke findes i databasen. BSim ville
  regne den uden rude. `search_windows` viser den med `problems`, og `set_window` afviser den.
- **31.01.14 "SuperLavE-Kr i Alu/træ"** har karmbredde 0. Hele hullet bliver glas. U bliver lav
  (kun rude + ψ), men solindfaldet stiger, fordi der er langt mere glas end med en træramme.
  I `office2_ren` gav skiftet fra "Door with glazing" 983 timer over 26 °C mod 1 før.
