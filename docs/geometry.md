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

**Adiabatiske sider:** et rum uden zone med `behave_like` = en zone er en virtuel zone, der følger
zonens temperatur (`SIMBUILD.CPP:668-689`, `:1262-1275`). Det er sådan BSim's eksempel Office2
modellerer naborum, og sådan `build_model` gør en side adiabatisk: et naborum bag siden.
En finish med `facing` = en zone blev fravalgt. `SIMBUILD.CPP:859-865` slår zonen op blandt
cellerne og finder den derfor sandsynligvis ikke.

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
  (3,6 × 6 × 3 m, sydvæg med to vinduer og udhæng, naborum på de fem andre sider) og kører det
  uden systemer sammen med originalen uden systemer. Med de samme overgangsmodstande, som Office2
  har sat i hånden, er den operative temperatur ens i alle 8.712 timer (forskel 0,0). Solindfaldet
  er også ens.
- `net_floor_area` og `net_volume` for samme kontor er 19,587 m² og 54,844 m³. Det er præcis BSim's
  egen indre skal i Office2.
- `test_topology_is_what_bsim_needs`: hver celle er lukket (hver kant bruges af præcis to flader),
  hver flade har to sider, finish k ligger på side k, og vinduets sider følger væggens.
