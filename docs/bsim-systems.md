# BSim-systemer: enheder, pr. zone/pr. m², styring og skemaer

Kilde: C:\Development\BSim (DISMDL = datamodel/XML-læsning, TSBI5 = simulering). Hjælpefil:
bsim02uk.chm, dekompileret til scratchpad\chm\uk\systems\*.htm (kaldet "help:" nedenfor).
Dialogetiketter: DISMDL/DisMdl.rc. Linjenumre gælder arbejdskopien på main (8efd61f).

## 0. Hovedkonklusioner

1. **Alle interne belastninger er absolutte pr. zone, ikke pr. m².** `number_of_people` er et
   antal personer i zonen. `heat_load` (EQUIPMENT) og `task`/`general` (LIGHTING) er kW for hele
   zonen. Simuleringen ganger dem kun med 1000 (kW -> W) og med skemaets procent. Arealet
   indgår ikke (TSBI5/SIMREG.CPP:773-785, 882-884, 1088, 1100-1105, 1178).
2. **Eneste pr.-m²-mulighed:** heltalsfeltet `unit` på HEATING og COOLING. `unit=0` betyder, at
   `max_power` og `HEATING_CTRL.min_power` er i kW. `unit=1` betyder W/m² gulvareal
   (`fac = unit ? floor_area : 1000`, SIMREG.CPP:409, 459, 553, og dialogens
   `unit[] = {"kW","W/m²"}`, DISMDL/heating.cpp:67, 2117).
3. **Luftmængder:** FAN `supply` er m³/s for hele zonen (DisMdl.rc:639 "Supply (m³/s)").
   VENTING og INFILTRATION `basic_air_change` er luftskifte i h⁻¹ af zonens volumen. MIXING
   `air_flow` er m³/s (help: systems_mixing).
4. **Gulvareal:** der findes intet XML-felt med zonens gulvareal. Simuleringen beregner det af
   geometrien (afsnit 5).
5. **Kortlægning fra system til kontrol:** SYSTEM peger på én komponent. Systemets
   `has_schedule` er en ordnet liste af SCHEDULE. Hver SCHEDULE har ét `has_control` og én
   `has_time_definition`. I hver time vælges den **første** SCHEDULE, hvis TIME_DEFINITION
   matcher. Ingen match betyder, at systemet er helt inaktivt i den time: det giver 0 W, 0
   luftskifte og ingen opvarmning (SYST.cpp:323-342, TS97.H:1366-1367, SIMREG.CPP:168).
6. **`SYSTEM.active == 0`:** systemet springes helt over ved opbygningen
   (TSBI5/SIMBUILD.CPP:755-756).
7. **Simuleringen bruger ikke `system_type`.** Typen kommer af komponentens klasse
   (`theSys->type = s1->OfType()`, SIMBUILD.CPP:760, SYST.cpp:318-321, CMPCTL2.h:235-2269).
   Enum-strengene hedder `.EQUIP_SYS.`, `.PEOP_SYS.` (ikke `.PEOPLE_LOAD_SYS.`), `.LIGHT_SYS.`,
   `.MIX_SYS.`, `.HEAT_SYS.`, `.COOL_SYS.`, `.VENTING_SYS.`, `.INFILT_SYS.`,
   `.VENTILATION_SYS.`, `.MOISTURE_SYS.`, `.SHUTTER_SYS.`, `.SHADING_SYS.`, `.WINREG_SYS.`,
   `.FLOORHT_SYS.` og `.HEAT_PUMP_SYS.` (SYST.cpp:107-124).

## 1. SYSTEM / SCHEDULE / TIME_DEFINITION / DAY_PROFILE

| Objekt | Felt | Enhed | Pr. zone/pr. m² | Betydning | Kilde |
|---|---|---|---|---|---|
| THERMAL_ZONE | has_service | liste af #ref SYSTEM | – | Zonens systemer. | DISMDL/SPAC2.cpp:1054 |
| SYSTEM | active | int 0/1 | – | 0: systemet ignoreres helt i simuleringen. Det er ikke det samme som "aktiv i denne time". | SYST.cpp:297; SIMBUILD.CPP:755-756 |
| SYSTEM | has_component | #ref | – | Præcis én komponent (HEATING, PEOPLE_LOAD, ...). Den afgør systemtypen. | SYST.cpp:298, 318-321 |
| SYSTEM | has_schedule | ordnet liste af #ref SCHEDULE | – | Ordnet. Første SCHEDULE, hvis TIME_DEFINITION matcher timen, vinder. Resten ignoreres i den time. | SYST.cpp:299, 323-342; help: systems_schedule |
| SYSTEM | system_type | enum | – | Gemmes, men simuleringen bruger det ikke (OfType bruges). | SYST.cpp:301; SIMBUILD.CPP:760 |
| SCHEDULE | has_control | #ref CONTROL-subtype | – | Kontrollen for den periode, fx DAY_PROFILE, HEATING_CTRL, VENTING_CTRL, LIGHT_CTRL eller ZONE_TEMP_CTRL. Afsnit 2 viser, hvilken type hvert system forventer. | SYST.cpp:130; SYST.h:89 |
| SCHEDULE | has_time_definition | #ref | – | Hvornår kontrollen gælder. Mangler den, giver det en modelfejl. | SYST.cpp:131; SIMBUILD.CPP:265-279 |
| TIME_DEFINITION | hour | tekst, fx "9-17 20" | – | Timer 1-24. Time n = intervallet (n-1):00-n:00. "9-17" = kl. 08-17. | SYST.cpp:83-98 (bit n-1), 279-289; SIMBUILD.CPP:2199-2202 (hour 0-23); help: systems_time |
| TIME_DEFINITION | day | tekst, fx "1-5" | – | Ugedage 1-7, hvor 1 = mandag. | SYST.cpp:283; SIT2.cpp:153-167; SIMBUILD.CPP:2179-2181; help: systems_time |
| TIME_DEFINITION | week | tekst, 1-53 | – | Uger. Alternativ til month. | SYST.cpp:285 |
| TIME_DEFINITION | month | tekst, 1-12 | – | Måneder. | SYST.cpp:285 |
| TIME_DEFINITION | (logik) | – | – | Matcher hvis hour **og** day **og** (month **eller** week) passer. Er hverken month eller week sat, er definitionen aldrig aktiv, og det er en modelfejl. | SYST.cpp:68-81, 279-289; SIMBUILD.CPP:274-280 |
| TIME_DEFINITION | tariff_class | int 0-7 | – | Kun energibogføring pr. tarif. Påvirker ikke belastningen. | SYST.cpp:170, 336; help: systems_time |
| DAY_PROFILE | hour | tekst, fx "50%1-24 100%9-15" | – | Procent pr. time. Senere angivelser overskriver tidligere. Ikke-angivne timer er 0 %. "17-7" går hen over midnat. Værdier over 100 klippes til 100 ved parsing. | SYST.cpp:440-478 (klip ved 461), 596-609 |
| DAY_PROFILE | percent | int | – | Bruges ikke i simuleringen (kun læst og skrevet). | SYST.cpp:367; grep i TSBI5: ingen brug |
| DAY_PROFILE | id | tekst | – | Særtilfælde: et id, der begynder med `@!-`, gør profilen negativ (fortegn -1). | SYST.cpp:599 |

**Kombination, som beregneren bør efterligne:**

- Effektiv værdi for en given time = nominel værdi × (DAY_PROFILE % / 100) for den første
  matchende SCHEDULE. Ingen match giver 0, og systemet er inaktivt.
- Flere SCHEDULE på ét SYSTEM: **den første matchende vinder**. De lægges ikke sammen.
- Driftstimer: timer, hvor en TIME_DEFINITION matcher **og** profilen er over 0.
- Hjælpen anbefaler at lægge en "Always"-definition sidst som opsamler (help: systems_schedule).
- **En DAY_PROFILE med 0 % i alle timer er en modelfejl.** BSim stopper med "DayProfile '…' never
  active" (`TSBI5/SIMBUILD.CPP:247-254`, `DayProfile::Active` i `SYST.h:323`). "Slukket" kan derfor
  ikke laves med et 0 %-skema forrest, kun ved at ingen TIME_DEFINITION matcher.
- Der findes ingen helligdage i BSim (ingen forekomster i DISMDL/TSBI5). Ferier og lukkeperioder
  laves med uger eller måneder.
- **Måned eller uge:** En definition med både `month` og `week` matcher i månederne **eller** ugerne.
  "All winter" i Office2 (måned 1-4 10-12, uge 1-53) er derfor aktiv hele året, så den nedsatte
  varme kører også om sommeren.

### Verificeret med BSimCLI 8.26.12.1 (v0.3, fase 2, Office2)

- `hour` "9-16" giver belysning i resultattimerne 9–16 og ikke i time 8 eller 17. "8-18" giver
  timerne 8–18. Time n er altså (n-1):00–n:00.
- At tage uge 28-31 ud af belysningens definition (`week` "1-27 32-53", `month` tom) giver 0 i
  2011-07-11 – 2011-08-07 (BSim-uger, `Calendar::wDay`). Alle andre timer er uændrede.

## 2. Komponenter og kontroller

Fælles regel: kontroltypen er den, SCHEDULE.has_control peger på i den aktuelle time.

### PEOPLE_LOAD (PeopSys), kontrol = DAY_PROFILE
| Objekt | Felt | Enhed | Pr. zone/pr. m² | Betydning | Kilde |
|---|---|---|---|---|---|
| PEOPLE_LOAD | number_of_people | antal personer (reel) | **pr. zone (absolut)** | Nominelt eller maksimalt antal personer i zonen. Skaleres med profilens %. | CMPCTL2.cpp:201, 215-233; SIMREG.CPP:773-785; SIMZONE.CPP:2827; help: systems_persons ("number of people in the thermal zone") |
| PEOPLE_LOAD | people_type | #ref PEOPLE | – | Persontype. Mangler den, er alle laster 0. | CMPCTL2.cpp:202, 217 |
| PEOPLE | person_heat | kW pr. person (tør varme) | pr. person | 0.1 = 100 W. Fordeles 50/50 mellem konvektion og stråling. | CMPCTL2.cpp:240; SIMREG.CPP:775, 789-791; DisMdl.rc:392 |
| PEOPLE | person_lat_heat | kW pr. person | pr. person | Latent varme, 100 % konvektiv. Udelades, hvis både fugt- og latentvarme-optionen er slået til. | CMPCTL2.cpp:244; SIMREG.CPP:779; DisMdl.rc:393 |
| PEOPLE | person_moist | kg/h pr. person | pr. person | Fugtafgivelse. | CMPCTL2.cpp:241; SIMREG.CPP:783; DisMdl.rc:394 |
| PEOPLE | person_co2 | l/h pr. person | pr. person | CO₂. Er den 0 i en gammel fil, sættes den til 204 × person_heat. | CMPCTL2.cpp:243-245, CMPCTL2.h:474-484; SIMREG.CPP:785; DisMdl.rc:391 |

Effektivt antal personer i time h = `number_of_people × DAY_PROFILE(h)/100`. Varmen er
`× person_heat × 1000` W. Personer/m² skal du selv beregne som number_of_people / gulvareal.

**Afvigelse:** varmen (qc/qs) lægges sammen over flere PeopSys i samme zone (`+=`). Det gør
`apeop`, `xpeop` og `peop_co2_ppm` ikke: de **tildeles** (`=`), så kun det sidste
people-system tæller i CO₂- og fugtbalancen. `GetPeople` returnerer kun det første
(SIMREG.CPP:781-791, SIMZONE.CPP:2818-2832).

### EQUIPMENT (EquipSys), kontrol = DAY_PROFILE
| Objekt | Felt | Enhed | Pr. zone/pr. m² | Betydning | Kilde |
|---|---|---|---|---|---|
| EQUIPMENT | heat_load | kW | **pr. zone** | Nominel varmeafgivelse fra udstyr. Effekt = heat_load × % × 1000 W. | CMPCTL2.cpp:463; SIMREG.CPP:882-884; DisMdl.rc:564 "Heat Load (kW)" |
| EQUIPMENT | part_to_air | – (0-1) | – | Konvektiv andel. Resten fordeles som stråling på fladerne. | CMPCTL2.cpp:464; SIMREG.CPP:886-890 |

Flere udstyrssystemer: varmen summeres (qc/qs `+=`). Udskriftsstørrelsen `aapp` bruger
`Set` og viser derfor kun det sidste system (SIMREG.CPP:888-892, TS97.H:347).

### LIGHTING (LightSys), kontrol = LIGHT_CTRL eller DAYLIGHT_CTRL
| Objekt | Felt | Enhed | Pr. zone/pr. m² | Betydning | Kilde |
|---|---|---|---|---|---|
| LIGHTING | task | kW | **pr. zone** | Arbejdspladsbelysning. Altid tændt, når en TIME_DEFINITION matcher. Påvirkes **ikke** af faktor eller %. 50 % konvektion, 50 % stråling. | CMPCTL2.cpp:411; SIMREG.CPP:1088-1096, 1168-1176; DisMdl.rc:519 |
| LIGHTING | general | kW | **pr. zone** | Almenbelysning. Med LIGHT_CTRL: `factor × general`, når solindfaldet er under grænsen. Med DAYLIGHT_CTRL: `general × LightEff(f)`. | CMPCTL2.cpp:412; SIMREG.CPP:1099-1105, 1178-1220; DisMdl.rc:525 |
| LIGHTING | general_lux | lux | – | Belysningsstyrke ved fuld almenbelysning. Bruges kun af dagslysstyring. | CMPCTL2.cpp:413; SIMREG.CPP:1188-1198 |
| LIGHTING | light_type | int | – | Kurve for effekt mod lys: 0 = glødelampe, 1 = lysstofrør (GUI-standard 1). | CMPCTL2.cpp:414; SIMREG.CPP:1143-1161; DisMdl.rc (spec_misc.json) |
| LIGHTING | daylight_limit | kW (totalt solindfald i zonen) | pr. zone | Almenbelysningen er tændt, når solindfaldet er under grænsen. LIGHT_CTRL.solar_limit tilsidesætter den, hvis den er over 0. | CMPCTL2.cpp:415; SIMREG.CPP:1099-1100 |
| LIGHTING | exhaust_part | – (0-1) | – | Andel af almenbelysningen, der går direkte til udsugningen. Gælder kun, når ventilationen har udsugning. | CMPCTL2.cpp:416; SIMREG.CPP:1107-1113 |
| LIGHT_CTRL | factor | – | – | Ganges på `general`, ikke på `task`. | CMPCTL2.cpp:439; SIMREG.CPP:1100 |
| LIGHT_CTRL | sun_limit | kW | – | Nedre solgrænse: over den slukkes almenbelysningen, hvis top > temp_max. | CMPCTL2.cpp:440; SIMREG.CPP:1125; DisMdl.rc:601 |
| LIGHT_CTRL | temp_max | °C (operativ) | – | Slukker almenbelysningen ved overtemperatur. | CMPCTL2.cpp:441; SIMREG.CPP:1115, 1125 |
| LIGHT_CTRL | solar_limit | kW | – | Tilsidesætter daylight_limit, hvis den er over 0. | CMPCTL2.cpp:442; SIMREG.CPP:1099 |

Nominel lys-W/m² = (task + general) × 1000 / gulvareal. Effektivt: task × 1000 + factor ×
general × 1000, når almenbelysningen er tændt.

### INFILTRATION (InfiltSys), kontrol = DAY_PROFILE
| Objekt | Felt | Enhed | Pr. zone/pr. m² | Betydning | Kilde |
|---|---|---|---|---|---|
| INFILTRATION | basic_air_change | h⁻¹ | pr. zonevolumen | n0. | CMPCTL2.cpp:363; SIMREG.CPP:1053-1054; DisMdl.rc:419 |
| INFILTRATION | temp_factor | h⁻¹/K^tp | – | ct. Ganges på \|t_luft − t_ude\|^temp_power. Er forskellen under 0.001, bruges 1. | CMPCTL2.cpp:364; SIMREG.CPP:1049-1054 |
| INFILTRATION | temp_power | – | – | tp. | CMPCTL2.cpp:365 |
| INFILTRATION | wind_factor | h⁻¹/(m/s) | – | cw × vindhastighed. | CMPCTL2.cpp:366; SIMREG.CPP:1054 |

`inf [W/K] = %/100 × vol × ρcp × (n0 + ct·|ΔT|^tp + cw·w) / 3600` (SIMREG.CPP:1047-1054).
Profilens % ganges på hele udtrykket. Uden for TIME_DEFINITION er der **ingen infiltration**.
Flere infiltrationssystemer: `inf =` betyder, at kun det sidste tæller. Simuleringen kan
desuden øge infiltrationen for at udligne luftbalancen (help: systems_infiltration).

### VENTING (VentingSys, udluftning/vinduer), kontrol = VENTING_CTRL
| Objekt | Felt | Enhed | Pr. zone/pr. m² | Betydning | Kilde |
|---|---|---|---|---|---|
| VENTING | basic_air_change | h⁻¹ | pr. zonevolumen | Grundluftskifte ved aktiv udluftning. | CMPCTL2.cpp:267; SIMREG.CPP:983 |
| VENTING | temp_factor / temp_power | h⁻¹/K^tp, – | – | Termisk drivkraft. | CMPCTL2.cpp:268-269; SIMREG.CPP:996-997 |
| VENTING | wind_factor | h⁻¹/(m/s) | – | Vindbidrag. | CMPCTL2.cpp:270; SIMREG.CPP:983 |
| VENTING | max_air_change | h⁻¹ | – | Loft. Ganges ikke med factor. | CMPCTL2.cpp:271; SIMREG.CPP:966, 1005-1006 |
| VENTING | natvent | int | – | 0 = empirisk model (basic_air_change, temp_factor, wind_factor). 1-5 = naturlig ventilation gennem vinduernes åbning (WINDOOR `a_frac`, standard 0 = lukket): 1 = type ud fra zonens geometri, 2 = ensidig, 3 = tværventilation, 4 = kombineret i to niveauer, 5 = kombineret. Den naturlige model bruger kun max_air_change × factor som loft og max_wind som grænse. | SIMBUILD.CPP:217-232; SIMWIN.CPP:185; NatVent.cpp |
| VENTING | has_venting_geometry | #ref | – | Læses ikke af simuleringen. Det er kun en hjælp i GUI'en, som beregner temp_factor (VENTING.CPP:418-440). Skriv `$`. PRESSURE_COEFF og CP_REF hører til ventilerede hulrum i fugtberegnede konstruktioner, ikke til udluftning (Moist.cpp:123-160). | |
| VENTING | sensor | #ref THERMAL_ZONE | – | Følerzone (default: zonen selv). | CMPCTL2.cpp:275; SIMREG.CPP:971-974 |
| VENTING_CTRL | set_point | °C (operativ, følerzone) | – | Udluftning starter, når top > set_point og top > t_ude. Reguleres ned mod set_point. | CMPCTL2.cpp:341; SIMREG.CPP:976-1025 |
| VENTING_CTRL | factor | – | – | Ganges på det beregnede luftskifte (`ar *= factor`, loftet er max_air_change). | CMPCTL2.cpp:342; SIMREG.CPP:1005, 936 |
| VENTING_CTRL | set_point_co2 | ppm | – | Over 0: CO₂-styret udluftning (RegVntPpm). | CMPCTL2.cpp:343; SIMREG.CPP:917-956 |

### VENTILATION (mekanisk) + FAN + RECOVERING_UNIT. Kontrol = ZONE_TEMP_CTRL, INLET_CTRL, VAV_CTRL, VAV2_CTRL, MOISTURE_CTRL, NIGHT_COOL_CTRL, RAC_CTRL eller NVVK_CTRL
| Objekt | Felt | Enhed | Pr. zone/pr. m² | Betydning | Kilde |
|---|---|---|---|---|---|
| VENTILATION | has_input_fan / has_output_fan | #ref FAN | – | Indblæsning og udsugning. | CMPCTL2.cpp:489-490 |
| VENTILATION | has_recovery_unit | #ref | – | Varmegenvinding. | CMPCTL2.cpp:491 |
| VENTILATION | max_heating_power | kW | pr. anlæg/zone | Varmeflade, loft over effekten. | CMPCTL2.cpp:483; SIMVENT.CPP:215-235; DisMdl.rc:650 |
| VENTILATION | max_cooling_power | kW, **negativ** | pr. anlæg/zone | Køleflade. | CMPCTL2.cpp:484; SIMVENT.CPP:248-260; DisMdl.rc:651 |
| VENTILATION | surface_temp | °C | – | Kølefladens overfladetemperatur. | CMPCTL2.cpp:485; SIMVENT.CPP:631 |
| VENTILATION | max_humidifier_output | kg/h | – | Befugter. | CMPCTL2.cpp:486; DisMdl.rc:653 |
| VENTILATION | air_source | #ref THERMAL_ZONE | – | Indblæsningsluftens kilde (default: udeluft). | CMPCTL2.cpp:492 |
| FAN | supply | **m³/s** | **pr. zone (absolut)** | Nominel luftmængde. Aktuel mængde = supply × vfrac, hvor vfrac = kontrollens part_of_nom_flow × air_frac (air_frac = 1, medmindre multizone eller PackCalc). | CMPCTL2.cpp:519; SIMREG.CPP:1259, 1336-1337; SIMVENT.H:110, 116; DisMdl.rc:639 |
| FAN | pressure_rise | Pa | – | Ventilatoreffekt = (V/1000) × Δp / η kW. | CMPCTL2.cpp:520; SIMVENT.CPP:141-156 |
| FAN | efficiency | – | – | Total virkningsgrad. Er den 0, bruges 1. | CMPCTL2.cpp:521; SIMVENT.CPP:141, 154 |
| FAN | part_to_air | – | – | Andel af ventilatoreffekten, der går til luften. | CMPCTL2.cpp:522; SIMVENT.CPP:143, 156 |
| RECOVERING_UNIT | max_heat, min_heat, max_cool, max_effectiveness | – | – | Virkningsgrader for varme, køling og fugt. | CMPCTL2.h:993-1000; DisMdl.rc:646-649 |
| ZONE_TEMP_CTRL | part_of_nom_flow | – | – | Faktor på FAN.supply (svarer til "factor"). | CMPCTL2.cpp:599; SIMREG.CPP:1259 |
| ZONE_TEMP_CTRL | heating_set_point / cooling_set_point | °C (operativ) | – | Eftervarmning, når top < heating_set_point. Køling, når top > cooling_set_point. | CMPCTL2.cpp:602-603; SIMVENT.CPP:576-630 |
| ZONE_TEMP_CTRL | min_air_temp / max_air_temp | °C | – | Grænser for indblæsningstemperaturen. | CMPCTL2.cpp:600-601; SIMVENT.CPP:535-548, 590, 627 |
| ZONE_TEMP_CTRL | inlet_air_hum, inlet_zone | fugtindhold (enhed UNCONFIRMED), #ref | – | Ønsket fugtindhold. Hvis inlet_zone er en anden zone, styres der ikke her. | CMPCTL2.cpp:604-605; SIMREG.CPP:1260-1261 |
| INLET_CTRL | part_of_nom_flow, te1, tinl1, te2, tinl2, slope_before1, slope_after2, inlet_air_hum | –, °C, °C/K | – | Konstant luftmængde med indblæsningskurve efter udetemperaturen. | CMPCTL2.cpp:563-576; SIMREG.CPP:1273-1275; SIMVENT.CPP:661-668 |
| NIGHT_COOL_CTRL | part_of_nom_flow | – | – | Faktor på supply, når natkøling kører. | CMPCTL2.cpp:733; SIMVENT.CPP:1181-1184 |
| NIGHT_COOL_CTRL | top_set_point | °C (operativ i følerzonen) | – | Start, når top > set_point + top_setp_dif og top − t_indblæsning > top_te_dif. Kører videre, mens top > set_point. | CMPCTL2.cpp:734-736; SIMVENT.CPP:1175-1177 |
| NIGHT_COOL_CTRL | min_inlet_air_temp, inlet_air_hum, vent_components, sensor, sensor_const | °C, –, bitmaske, #ref | – | Forkonditionering. | CMPCTL2.cpp:737-741; SIMVENT.CPP:1186 |
| VAV_CTRL / VAV2_CTRL | max_factor, air_set_point, cooling_set_point, co2_set_point, ... | –, °C, °C, ppm | – | Variabel luftmængde op til supply × max_factor. | CMPCTL2.h:1184-1263; SIMREG.CPP:1277-1304; SIMVENT.CPP:748 |

Ventilation i l/s = `supply × 1000 × part_of_nom_flow`. Delt med gulvareal giver l/s·m², delt
med antal personer giver l/s·person. Der er ingen DAY_PROFILE-procent på mekanisk ventilation.
Variation sker kun via SCHEDULE-valg af kontrol, og uden match er anlægget slukket.
**Flere ventilationssystemer i samme zone:** zonen har én `vp`-struktur, som hver
SetupVentilation overskriver. I praksis tæller kun det sidste aktive system
(SIMREG.CPP:1241-1339).

### HEATING (HeatSys), kontrol = HEATING_CTRL (eller FLOOR_HEAT_CTRL)
| Objekt | Felt | Enhed | Pr. zone/pr. m² | Betydning | Kilde |
|---|---|---|---|---|---|
| HEATING | max_power | kW hvis unit=0, W/m² hvis unit=1 | **afhænger af `unit`** | Maksimal effekt ved design_temp. | CMPCTL2.cpp:101, 104; SIMREG.CPP:406-410, 456-460; heating.cpp:67; help: systems_heating "Unit" |
| HEATING | unit | int 0/1 | – | 0 = kW absolut, 1 = W/m² gulvareal. | CMPCTL2.cpp:104 |
| HEATING | fixed_part | – (0-1) | – | Andel af den tilgængelige effekt, der altid afgives i skemaperioden, uafhængigt af termostaten. | CMPCTL2.cpp:102; SIMREG.CPP:410, 421-425 |
| HEATING | part_to_air | – | – | Konvektiv andel. | CMPCTL2.cpp:103; SIMREG.CPP:423-425, 492 |
| HEATING | central | bool | – | Knyttet til central varmepumpe (PackCalc). | CMPCTL2.cpp:105; SIMREG.CPP:412 |
| HEATING_CTRL | set_point | °C, operativ (top i sensorzonen) | – | Varmesætpunkt. Ingen varme, når top ≥ set_point. | CMPCTL2.cpp:128; SIMREG.CPP:444-447, 479 |
| HEATING_CTRL | factor | – | – | Ganges på den tilgængelige effekt. | CMPCTL2.cpp:127; SIMREG.CPP:410, 460 |
| HEATING_CTRL | design_temp, te_min | °C ude | – | Lineær effekt fra min_power ved te_min til max_power ved design_temp. | CMPCTL2.cpp:129, 131; SIMREG.CPP:401-407; help: heating_ctrl |
| HEATING_CTRL | min_power | samme enhed som max_power (kW eller W/m²) | følger unit | Minimumseffekt. | CMPCTL2.cpp:130; SIMREG.CPP:406, 409 |
| HEATING_CTRL | sensor | #ref THERMAL_ZONE | – | Følerzone. | CMPCTL2.cpp:132; SIMREG.CPP:439-444 |

Uden for TIME_DEFINITION er der ingen varme (help: heating_ctrl). Opvarmningssætpunktet for en
periode er altså `set_point` fra HEATING_CTRL i den første matchende SCHEDULE.

### COOLING (CoolSys), kontrol = **HEATING_CTRL**-entitet (eller FAN_COIL_CTRL)
| Objekt | Felt | Enhed | Pr. zone/pr. m² | Betydning | Kilde |
|---|---|---|---|---|---|
| COOLING | max_power | kW eller W/m² (unit), **negativ** | afhænger af `unit` | Maksimal køleeffekt. | CMPCTL2.cpp:387-389; SIMREG.CPP:550-556; DisMdl.rc:497; help: systems_cooling |
| COOLING | part_to_air, unit, central | –, 0/1, bool | – | Som for HEATING. | CMPCTL2.cpp:388-390 |
| HEATING_CTRL (som kølekontrol) | set_point | °C (operativ) | – | Køling, når top > set_point. | SIMREG.CPP:513-545; heating.cpp:798, 816 |
| HEATING_CTRL (som kølekontrol) | factor, design_temp, te_min, min_power | – | – | Samme rolle, med kurven spejlet. | SIMREG.CPP:548-556 |

### MIXING (MixSys), kontrol = MIXING_CTRL
| Objekt | Felt | Enhed | Pr. zone/pr. m² | Betydning | Kilde |
|---|---|---|---|---|---|
| MIXING | air_flow | m³/s | pr. zone | Overført luft fra air_source (zone). | CMPCTL2.cpp:155-156; SIMREG.CPP:251-255; help: systems_mixing |
| MIXING_CTRL | factor | – | – | Ganges på air_flow. **Er factor under 0.01, bruges 1.0.** | CMPCTL2.cpp:178; SIMREG.CPP:244-246 |
| MIXING_CTRL | has_profile | #ref DAY_PROFILE | – | Ekstra timeprofil, ganges på. | CMPCTL2.cpp:179; SIMREG.CPP:248-249 |
| MIXING_CTRL | temp_limit, temp_difference, min_outdoor_temp | °C, K, °C | – | Betingelser. temp_difference = 0 betyder altid aktiv (når t_ude ≥ min_outdoor_temp). | CMPCTL2.cpp:175-177; SIMREG.CPP:225-240 |

### HEAT_PUMP (HeatPumpSys) – kort
Felterne er `has_type` (enum), `heating` og `dhw` (#ref HP_CMP med nom_eff, nom_cop, ...),
se CMPCTL2.cpp:1236-1245 og CMPCTL2.h:2266. I zonen gemmes kun `hpSys`
(SIMREG.CPP:205-207). Systemet giver ingen direkte intern belastning.

- **Det er kun en efterberegning.** Efter hver time beregner HeatPump.cpp:70-153 varmepumpens varme
  (`qHeatPump`) og el (`qHeatPumpEl`) ud fra zonens allerede beregnede varmebehov. Zonens
  temperaturer ændres ikke.
- **Kontrol:** DAY_PROFILE.
- **Varmt vand:** Behovet er kodet til 0 (HeatPump.cpp:81), så `dhw`-enheden gør i praksis intet.
- **Krav:** Ethvert varmepumpesystem kræver `DIS_PROJECT/has_design_parm` (DESIGN_PARM med ti, tu, tg
  og n; GUI-standard 20 / −12 / 10 / 0,17, DISVIEW/DEFAULT.CPP:388-396). Ellers stopper kørslen med
  "Default Heatloss Parameters is missing" (SIMBUILD.CPP:1394-1428).
- **`central`:** `central` på HEATING og COOLING kobler til den eksterne PackCalc-DLL, ikke til
  varmepumpen.

### Gulvvarme og -køling (FLOOR_HT, `.FLOORHT_SYS.`) og FLOOR_HEAT_CTRL
- **FLOOR_HT** har felterne `id, max_area, size1, size2, pipe_dist, pipe_ext_diam, pipe_wall_thick,
  pipe_wall_thc, layer, has_pipe_surf_type (.OTHER_TYPE./.G_TYPE.), destination` (CMPCTL2.h:1930).
  - Modellerne i BSimFht/Models bruger et gammelt skema (`pipe_int_diam`, `.SNAKE.`).
  - `destination` er den konstruktion i zonen, rørene ligger i.
  - `layer` tælles fra zonens side, og rørene ligger mellem lag `layer-1` og `layer`. Lag 1 til
    antal lag − 1 er gyldige; ellers stopper kørslen med "Missing Destination"
    (SIMZONE.CPP:327-347).
  - Kræver BSimFht.dll.
- **FLOOR_HT_CTRL** er `id, has_mode, heat_data, cool_data, zone_sensor`.
  - Vandets kurver ligger i to FHT_DATA-objekter. Begge skal findes (SIMZONE.CPP:304-321).
  - `has_mode` og `zone_sensor` læses ikke af BSimCLI.
- **FLOOR_HEAT_CTRL** på et HEAT_SYS lægger varmen i et lag af `destination`. Med `layer` ≤ 0
  stråler den fra overfladen. Med negativ `max_power` køler den, og `max_surf_temp` er da den
  laveste overfladetemperatur (TSBI5/FloorHt.cpp:43-78).
- **FAN_COIL_CTRL** på et COOL_SYS tænder over `set_point` (operativ). Effekten skaleres med
  zonens lufttemperatur mellem `temp_coil` og `design_temp` (SIMREG.CPP:604-660).
  Byggetrinnet tjekker den ikke.

## 3. Hvilken kontrol hører til hvilket system
| System (komponent) | Forventet has_control-type | Kilde |
|---|---|---|
| PEOPLE_LOAD, EQUIPMENT, INFILTRATION, MOISTURE_LOAD | DAY_PROFILE (procent pr. time) | SIMREG.CPP:771, 880, 1045, 800 |
| LIGHTING | LIGHT_CTRL eller DAYLIGHT_CTRL | SIMREG.CPP:1062-1071 |
| VENTING | VENTING_CTRL | SIMREG.CPP:900, 962 |
| HEATING | HEATING_CTRL eller FLOOR_HEAT_CTRL | SIMREG.CPP:290-299 |
| COOLING | HEATING_CTRL eller FAN_COIL_CTRL | SIMREG.CPP:515-529 |
| VENTILATION | ZONE_TEMP_CTRL, INLET_CTRL, VAV_CTRL, VAV2_CTRL, MOISTURE_CTRL, NIGHT_COOL_CTRL, RAC_CTRL, NVVK_CTRL | SIMREG.CPP:1254-1334 |
| MIXING | MIXING_CTRL (+ valgfri DAY_PROFILE) | SIMREG.CPP:221, 248 |

Kontrollen castes uden typetjek for de DAY_PROFILE-baserede systemer. En forkert type i XML
giver derfor udefineret opførsel. Byggeskridtet tjekker kun, at kontrol og tid findes, og at
en DAY_PROFILE er "aktiv" (har mindst én time over 0) (SIMBUILD.CPP:246-288).

## 4. Tidsløkke
- Hver time (hour 0-23) kaldes `Scheduled(nMonth, nWeek, nDay, hour)` for alle systemer. Alle
  argumenter er 0-baserede (SIMBUILD.CPP:2179-2202).
- Resultatet er `active = tariff >= 0` (TS97.H:1366-1367), og `GetComp` springer inaktive
  systemer over (SIMREG.CPP:166-212).
- Effekten er konstant i hele timen. DAY_PROFILE slås op med samme 0-baserede time
  (`prof[h]`, SYST.cpp:603-609).

## 5. Gulvareal og volumen (til pr.-m²-tal)
Der er intet felt "floor_area" på THERMAL_ZONE. Felterne er `id`, `solar_to_*`, `kappa`,
`top_height`, `top_frac`, `composed_of` og `has_service` (SPAC2.h:385). Simuleringen gør
følgende:

- `ThermalZone::FloorArea(ag, an)`: sum over ROOM i `composed_of` (kun type ROOM)
  (SPAC2.cpp:1221-1243).
  - Netto `an` = `Room.has_inner_shell` (CELL) → `Cell::FloorArea()` (SPAC2.cpp:989-998).
  - Brutto `ag` = `Room.represented_by_cell` (CELL) → `Cell::FloorArea()`.
  - `Cell::FloorArea()` = Σ `FACE.area` (XML-felt `area`, TOP3D.h:211) for alle FACE_SIDE i
    `CELL.bounded_by`, hvis indadvendte normal (`FACE_SIDE.has_normal`, x/y/z) har hældning
    ≤ 30° fra +z, dvs. et gulv (TOP3D.cpp:277-292, 548-562).
  - Har et rum ingen inner shell, returnerer funktionen false.
- Simuleringen bruger **nettoarealet**: `theZone->floor_area = fan` (SIMBUILD.CPP:743-745).
  Det bruges kun til HEATING og COOLING med `unit=1` (og FloorHt).
- Hvis FloorArea returnerer false, sættes floor_area ikke, og SimZone-konstruktøren
  initialiserer den ikke (TS97.H:539). Værdien er da UNCONFIRMED (sandsynligvis 0).
- Volumen til luftskifte: `vol` = netto (min(inner shell-volumen, cellevolumen) pr. rum), eller
  brutto hvis netto er 0. Begge kommer fra `CELL.volume` (SIMBUILD.CPP:738-739,
  SPAC2.cpp:1192-1219, TOP3D.cpp:102).

## 6. Fejlkilder og afvigelser at kende
- Flere systemer af samme type i én zone:
  - Varme, køling, udstyr, lys og persontilskud til varmebalancen summeres.
  - Infiltration (`inf =`), personers CO₂ og fugt samt mekanisk ventilation (`vp`) overskrives:
    kun det sidste system tæller (SIMREG.CPP:781-785, 1053, 1241-1339).
- Infiltrationens temperaturled bruger lufttemperaturen `air.T()`, ikke operativ temperatur som
  i hjælpen (SIMREG.CPP:1049).
- Help påstår, at værdier over 100 % giver nominel last. Det stemmer med koden, som klipper til
  100 ved parsing. Negative tal kan ikke angives i strengen (parseren læser `-` som
  intervaltegn). Negativ profil fås kun via id-præfikset `@!-` (SYST.cpp:461, 599).
- Mandag = 1 kommer fra hjælpen. Kalenderen (`wDay`) bruger `week1` (første mandag?). Hvilken
  dag der er 1, er kun bekræftet via help, ikke i koden: UNCONFIRMED (SIT2.cpp:153-167).
- Enheden på `inlet_air_hum` er kg/kg (ZONE_TEMP_CTRL-standarden er 0,007). GUI'ens 0,07 på
  INLET, VAV, VAV2 og NIGHT_COOL er sandsynligvis en tastefejl.

## 7. CO₂ ude (SITE/co2)

Udeniveauet for CO₂ er `SITE/co2` i ppm. Er værdien 0 eller mangler den, bruges `Site::std_co2 = 400`
(DISMDL/SIT2.h:153, SIT2.cpp:589, TSBI5/SIMBUILD.CPP:527). Ifølge Mikkel gemte modeller fra BSim 7.16
350 ppm. Det er rettet fra 7.23, så nye modeller lavet i 8.26 bruger 400 ppm. En gammel model, der gemmes i
en ny version, beholder dog 350, fx `examples/Testroom_8.26.12.1.bsimxml` og `Office2.disxml`.
`check_model` advarer, og `check_results` bruger modellens eget udeniveau.

## 8. Alle systemer og styringer (add_system og set_control)

Kortlagt fra kildekoden i december 2026. Felter, standardværdier og fil:linje for hvert objekt
ligger i `docs/reference/bsim-systems-spec/*.json`, og kataloget er
`server/bsim_mcp/adapter/system_catalog.py`. Hver kombination af system og styring er kørt med
BSimCLI 8.26.12.1 (`tests/test_systems.py::test_real_run`).

| System | Sidder på | Styringer, som simuleringen accepterer (først = standard) | Skal angives |
|---|---|---|---|
| Personer `.PEOP_SYS.` | zone | DAY_PROFILE | number_of_people |
| Udstyr `.EQUIP_SYS.` | zone | DAY_PROFILE | heat_load (kW) |
| Infiltration `.INFILT_SYS.` | zone | DAY_PROFILE | basic_air_change |
| Fugt `.MOISTURE_SYS.` | zone | DAY_PROFILE | load (kg/h), eller evap_model 1/2 + water |
| Belysning `.LIGHT_SYS.` | zone | LIGHT_CTRL, DAYLIGHT_CTRL | general (kW) |
| Opvarmning `.HEAT_SYS.` | zone | HEATING_CTRL, FLOOR_HEAT_CTRL | max_power, set_point (+ destination) |
| Køling `.COOL_SYS.` | zone | HEATING_CTRL, FAN_COIL_CTRL | max_power (negativ), set_point |
| Udluftning `.VENTING_SYS.` | zone | VENTING_CTRL | basic_air_change |
| Ventilation `.VENTILATION_SYS.` | zone | ZONE_TEMP_CTRL, INLET_CTRL, VAV_CTRL, VAV2_CTRL, MOISTURE_CTRL, NIGHT_COOL_CTRL, RAC_CTRL, NVVK_CTRL | supply (m³/s), RAC også min_supply_ratio |
| Blanding `.MIX_SYS.` | zone | MIXING_CTRL (+ valgfri DAY_PROFILE) | air_flow, air_source |
| Gulvvarme/-køling `.FLOORHT_SYS.` | zone | FLOOR_HT_CTRL (+ 2 FHT_DATA) | destination, layer ≥ 1 |
| Varmepumpe `.HEAT_PUMP_SYS.` | zone | DAY_PROFILE | nom_eff, nom_cop |
| Solafskærmning `.SHADING_SYS.` | vindue | SHADING_CTRL, SENSOR_CTRL, BLIND_CTRL, GLARE_CTRL | – |
| Skodder `.SHUTTER_SYS.` | vindue | TEMP_CTRL | – |
| Vinduesregulering `.WINREG_SYS.` | vindue | – | bruges ikke af simuleringen |

- **Hvor systemerne skal sidde:** Vinduessystemer virker kun i `WINDOOR/has_service`
  (SIMBUILD.CPP:975-993, 1553-1568). Lagt på en zone bliver de kontrolleret, men aldrig brugt.
  GUI'en tillader ét system af hver type pr. vindue.
- **Forkert styringstype:** Personer, udstyr, infiltration, fugt, varmepumpe, blanding,
  udluftning, skodder og gulvvarme læser styringen uden at tjekke typen, så en forkert type giver
  udefineret opførsel. Varme, køling, lys, ventilation og solafskærmning skifter på typen.
  Ukendte typer ignoreres uden fejl, og på lys giver det intet lys den time.
- **`.WINREG_SYS.`:** TSBI5 bruger det ikke. Vinduesåbning simuleres som udluftning med
  `natvent` 1-5 og vinduernes `a_frac`.
- **Dagslysfaktorer:**
  - DAYLIGHT_CTRL kræver et udvendigt vindue i zonen med `sf1`-`sf3` > 0 (SIMZONE.CPP:436-459).
  - BLIND_CTRL og GLARE_CTRL kræver REF_POINT med en SOLAR_LIGHT_FACTOR for vinduet
    (SIMWIN.CPP:523-582).
  - BSim's dagslysberegning skriver dem.
- **RAC_CTRL:** Indblæsningen er `min_supply_ratio` × `supply` (SIMREG.CPP:1321). GUI'ens
  standard 0 giver ingen luft.
- **Nye objekter fra GUI'en er ugyldige:** TIME_DEFINITION (tom måned og uge) og DAY_PROFILE
  (tom `hour`) får BSim til at stoppe. `add_system` skriver derfor altid gyldige værdier.
- **Eksempelmodeller med fejl:** 78 af 99 VENTILATION-objekter i BSim's eksempelmodeller peger
  på forkerte objekttyper (fx Office2's `has_input_fan` → RECOVERING_UNIT). Brug
  Tests/Models/TestroomVentilation eller Office2Co2 som forlæg.
