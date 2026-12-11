# IFC-modeller og plantegninger

Fra v0.5.1. Formålet er at give Claude projektets eget grundlag, så BSim-modellen bygges og
kontrolleres ud fra de rigtige rum, arealer, vinduer og konstruktioner. Pluginnet læser kun IFC og
tegninger; det tegner ikke geometri ud fra dem. Afviger rum eller vinduer, rettes geometrien i
BSim's GUI, eller en ny model af kasseformede rum tegnes med `build_model` (`docs/geometry.md`). Værdier (systemer,
skemaer, opbygninger) kan rettes med pluginets værktøjer.

| Format | Læses | Med |
|---|---|---|
| IFC (`.ifc`, `.ifczip`; IFC2X3, IFC4, IFC4X3) | ja | IfcOpenShell (LGPL-3.0) |
| PDF-plantegning | ja: sider som billeder + tekstlaget | pypdfium2 (Apache-2.0/BSD) og pdfplumber (MIT) |
| PNG, JPG, TIF | ja: som billede | Pillow |
| Revit (`.rvt`) | nej, lukket format | eksportér IFC fra Revit |
| DWG/DXF | nej | udskriv som (vektor-)PDF |

## IFC (`adapter/ifc.py`)

| Værktøj | Indhold |
|---|---|
| `read_ifc` | etager, rum, udvendige åbninger pr. orientering, konstruktioner, noter om manglende data |
| `ifc_spaces` | alle `IfcSpace` med GlobalId, navn, langt navn, etage, anvendelse, areal, højde, volumen og kilde |
| `ifc_element` | ét element (GlobalId, `#id` eller navn) med materialer og alle property/quantity sets |
| `compare_ifc` | BSim-model mod IFC (se nedenfor) |

**Hvor værdierne kommer fra.** Først fra filens egne mængder og egenskaber, ellers fra geometrien.
Hvert rum fortæller i `source`, hvilken det blev:

| Værdi | Fra (i rækkefølge) |
|---|---|
| Rumareal | `Qto_SpaceBaseQuantities.NetFloorArea`, `GrossFloorArea`, ellers geometriens fodaftryk |
| Rumvolumen | `NetVolume`, `GrossVolume`, ellers geometriens volumen |
| Vinduesareal | `Qto_WindowBaseQuantities.Area`, `OverallWidth × OverallHeight`, ellers geometriens største side |
| U-værdi | `Pset_*Common.ThermalTransmittance` |
| g-værdi | `Pset_WindowCommon.SolarHeatGainTransmittance` |
| Udvendig | `Pset_*Common.IsExternal` (mangler den, tælles åbningen som udvendig) |
| Lag | `IfcMaterialLayerSet` på elementet eller dets type |
| Anvendelse | `Pset_SpaceCommon.OccupancyType`, ellers `ObjectType` |

Mængder omregnes fra projektets enheder til m, m² og m³. Eksportér med *base quantities*, så
arealerne er forfatterprogrammets egne (Revit: "Export base quantities" og "Export rooms").

**Orientering.** Et vindue vender den vej, dets tyndeste vandrette akse peger, væk fra bygningens
midte (gennemsnittet af rummenes midtpunkter). Retningen drejes med `TrueNorth` fra
geometrikonteksten, når den er angivet. Den angives i otte sektorer: N, NØ, Ø, SØ, S, SV, V, NV.
Metoden er afprøvet på en drejet testbygning. I en bygning med gårde eller vinkler kan "væk fra
midten" tage fejl for vinduer mod gården.

### Sammenligning (`compare_ifc`)

Rummene parres ved samme navn: BSim-rummets eller zonens id lig `IfcSpace`'s navn, lange navn
eller GlobalId. Ellers bruges `mapping`. For hvert par vises areal og volumen med afvigelse i
procent.

Pr. kategori vises det samlede areal og U-værdierne:

| Kategori | BSim | IFC |
|---|---|---|
| Ydervæg | grænse "external wall…" | `IfcWall` med `IsExternal` |
| Tag | grænse "roof…" | `IfcRoof` og `IfcSlab` med type `ROOF` |
| Gulv mod terræn/ude | grænse "floor (to outside/ground)…" | `IfcSlab` med `IsExternal` |
| Vinduer/døre (ude) | `WINDOOR` i ydervæg eller tag | `IfcWindow` og `IfcDoor`, der ikke er markeret indvendige |

Afvigelser over `tolerance_pct` (standard 5 %) står i `afviger`. Arealer defineres ikke ens
overalt, så nogle procents forskel er normalt:

- BSim's gulvareal ligger inden for rummets indre skal.
- BSim's vægflader kan være brutto, mens IFC's `NetSideArea` er uden vinduer.
- BSim-modellen dækker ofte kun en del af bygningen.

## Plantegninger (`adapter/drawings.py`, `read_drawing`)

- **Billeder:** Hver side (højst 4 pr. kald) renderes som PNG. MCP-svaret har billederne med som
  `ImageContent`, så Claude ser tegningen. Billederne gemmes også i `<navn>_sider/` ved siden af
  tegningen eller i `output_dir`. Den længste kant er som standard 1568 px; større billeder skaleres
  alligevel ned af klienten.
- **Zoom:** Med `region` (`[x0, y0, x1, y1]` i brøkdele af siden fra øverste venstre hjørne)
  renderes kun en del i fuld opløsning.
- **Tekstlag i vektor-PDF:**
  - Linjer med position i mm fra øverste venstre hjørne. Ord på samme højde deles, når
    mellemrummet er over to teksthøjder, så etiketter i rum side om side holdes adskilt.
  - Målestok (`1:100`, `M 1:50`).
  - Rumetiketter: et areal (`19,6 m²`, `4.5 m2`) med navnet fra samme linje eller op til to linjer
    lige over.
- **Ingen tekst:** En scannet eller fladgjort side har intet tekstlag. Så må Claude læse den på
  billedet. Tal aflæst på et billede er usikre og bruges kun som groft tjek.

## Begrænsninger

- Ingen opbygning af geometri ud fra IFC. Det ville kræve, at XML'ens flader, celler og rum genereres
  ud fra IFC's geometri, og det er et projekt for sig.
- Ældre IFC-eksporter uden `IfcSpace` giver ingen rum. Noten i `read_ifc` siger det.
- IFC's U- og g-værdier for vinduer vises kun til sammenligning. BSim-vinduets opbygning kommer
  stadig fra BSim-databasen.
