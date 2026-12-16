# Geometri: ny model af kasseformede rum (`build_model`)

Adapter: `server/bsim_mcp/adapter/geometry.py`. Det, BSim kræver af filen, er læst i BSim's
kildekode (kun læst).

## Hvad BSim regner selv, og hvad filen skal indeholde

Før simuleringen bygger BSimCLI den afledte geometri op igen:
- `Building::Initialize` (`DISMDL/SPAC2.cpp:334-346`) og `Cell::Initialize` (`DISMDL/TOP3D.cpp:339-385`)
  regner fladernes areal og omkreds, kanternes længde, cellens volumen og fladesidernes
  indadvendte normaler.
- `Room::CalcInnerShell` (`SPAC2.cpp:805-888`) kasserer den gemte indre skal og bygger en ny. Hver
  flade flyttes indad med elementets tykkelse fra databasen: hele tykkelsen mod det fri, det halve
  mod et andet rum (`InwardOffset`, `:715-742`). Gulvareal og nettovolumen kommer fra den indre skal.

Filen skal have korrekt topologi:
- `VERTEX`-objekter, der deles mellem fladerne. Hjørner matches på objekt, ikke på koordinater
  (`SPAC2.cpp:113`).
- `EDGE`s, der lukker hver flades løkke.
- To `FACE_SIDE`s pr. `FACE`. Rummets sider står i `CELL/bounded_by` med `faces_cell` sat. Siden
  mod det fri har tom `faces_cell`.
- Én `CONSTRUCTION` med `of_type` på hver flade (`SIMBUILD.CPP:831` tjekker ikke for null).
- Finish nr. k i `has_finish` hører til side nr. k i `has_face_side` (`TSBI5/SIMFACE.CPP`).
- Et vindue er sin egen `FACE` i væggens plan. Det er ikke et hul i væggen. Væggens konstruktion
  har det i `includes_segments`, og simuleringen trækker selv arealet fra (`SIMBUILD.CPP:890-901`).
  Vinduets sider får væggens celler i samme rækkefølge (`TOP3D.cpp:359-377`).
- Udhæng og sideskærme er kun tal: `RELATIVE_POSITION` depth og distance (`SIMWIN.CPP:138-153`).

**Adiabatiske sider: fladen vender mod sin egen zone (standard).** En side, der ligger inde i
bygningen mod rum, der ikke modelleres, bliver én flade. Fladens yderside har ingen celle, og
finishen på ydersiden har `facing` = rummets egen zone. Det svarer til "Facing" på en finish i
BSim's GUI (`DISVIEW/propdlg.cpp:362`).
- `SimBuilding` registrerer hver termisk zone blandt sine celler: `AddCell(theZone, (Cell*)tz)`
  med kommentaren "To be able to find FaceSide facing tz" (`SIMBUILD.CPP:739`).
- Fladens anden side slås derfor op som zonen (`:866-873`, `:1079-1083`). Begge sider udveksler
  varme med den samme zone, som en indervæg inden for en zone gør. Der går ingen varme ud.
- Den indre skal tager halvdelen af tykkelsen, som mod et naborum (`SPAC2.cpp` `InwardOffset`).
- Ydersidens overgangsmodstand er en indvendig. For gulv og loft er de byttet om
  (`ENCL.cpp` `Finish::Rcomb`).
- Fladen får typen `internal_wall` eller `internal_floor`. Vinduer i en adiabatisk side afvises.
- `describe_model` og `check_model` viser den som `facing zone (<zone>)`, ikke som ydervæg.

Den tidligere note i denne fil, at `facing` "sandsynligvis ikke" virker, var forkert. Linje 739
var overset.

**Med naborum (`adiabatic_as="neighbour"`):** et rum uden zone med `behave_like` = zonen er en
virtuel zone, der følger zonens temperatur (`SIMBUILD.CPP:668-689`, `:1262-1275`). Sådan
modellerer BSim's eksempel Office2 naborum. Det giver et ekstra rum (`neighbour_depth` dybt) bag
hver adiabatisk side.

## Byggeren

- Akser: x mod øst, y mod nord, z op. BUILDING `rotation` er 0.
- Mål er til væggenes midte, som BSim tegner. Svaret giver også nettomål efter BSim's regel.
- Rum, der rører hinanden, skal dele hele sider. Siden bliver én flade med to sider. Delvis
  berøring afvises, for den kræver delte flader med T-samlinger.
- Rollerne `external_wall`, `internal_wall`, `roof`, `ground_floor`, `internal_floor` og `window`
  vælges ud fra topologien. Typerne kommer fra `constructions`, ellers fra skabelonens `DEFAULTS`.
- Finishes har `r = 0`, ligesom når BSim's GUI tegner. Så bruger BSim sine standardmodstande
  (`Finish::Rcomb`, `ENCL.cpp:505`).
- Skabelonen: projekt, sted, vejrfil, database, standarder, resultatliste og elementtyper beholdes.
  Rum, geometri, konstruktioner, vinduer og systemer fjernes. Resultatlisten tømmes, for den nævnte
  skabelonens zoner.
- Rummet hedder `<id>_room`, når zonen hedder `<id>`. Konstruktionerne hedder `<rum>_<side>`, og
  `<rum>_<side>__<andet rum>` mellem to rum. Vinduerne hedder `<rum>_win<n>`.

## Kontrol

- `tests/test_geometry.py::test_rebuilt_office_simulates_like_bsims_own` bygger Office2's kontor
  (3,6 × 6 × 3 m, sydvæg med to vinduer og udhæng, adiabatisk på de fem andre sider) og kører det
  uden systemer sammen med originalen uden systemer. Begge varianter køres: siderne mod egen zone
  og naborum. Med de samme overgangsmodstande, som Office2 har sat i hånden, er den operative
  temperatur ens i alle 8.712 timer (forskel < 1e-9) i begge. Solindfaldet er også ens.
- `net_floor_area` og `net_volume` for samme kontor er 19,587 m² og 54,844 m³. Det er præcis BSim's
  egen indre skal i Office2.
- `test_topology_is_what_bsim_needs`: hver celle er lukket (hver kant bruges af præcis to flader),
  hver flade har to sider, finish k ligger på side k, og vinduets sider følger væggens.
