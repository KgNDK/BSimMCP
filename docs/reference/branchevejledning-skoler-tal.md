# Branchevejledning for indeklima i skoler (Teknologisk Institut, 1. udg. 2021) – kvantitative værdier til BSim-checker

Kilde: `skoler.txt` (tekstudtræk, 104 sider). "Side" = sidetal i PDF'en (markeret `=== side N ===`).
Citater er ordret fra tekstudtrækket (inkl. evt. udtræksfejl). Værdier er ikke afrundet.
"Afledt" betyder beregnet af mig ud fra værdier i vejledningen – ikke stående i teksten.

## 0. Gyldighedsområde / rumtyper

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Omfattede rumtyper | Klasselokaler (inkl. specialundervisning) og arealer til gruppearbejde | Kun disse to har kravtabeller (Tabel 2 og 3) | – | 51 | "Klasselokaler, herunder lokaler til specialundervisning" / "Arealer og lokaler, der benyttes i undervisningen til f.eks. gruppe- og projektarbejde" |
| Faglokaler | Faglokale (fysik/kemi, musik, idræt, skolekøkken) | Ikke dækket; klasselokale-krav "kan" bruges for en del faglokaler | – | 9, 52 | "Indeklimakrav til faglokaler som f.eks. fysik/kemi-lokaler, musik, idræt og skolekøkkener er som udgangspunkt af særlig karakter, hvorfor design og krav til indeklimaet skal behandles særskilt." / "For en del faglokaler vil krav til klasselokaler kunne benyttes" |
| Gymnastiksal | Gymnastik/idræt | Ikke dækket (ingen værdier) | – | 52 | "specifikke regler og krav til f.eks. musiklokaler, gymnastiksale eller fysiklokaler, som ikke er dækket af nærværende vejledning" |
| Kontor, forberedelse, møde | Kontor/møderum | Henvisning til "Branchevejledning for Indeklimaberegninger" – ingen værdier her | – | 9, 52 | "For kontorer, forberedelsesrum og mødelokaler henvises der til ”Branchevejledning for Indeklimaberegninger”." |
| SFO | SFO-lokale | Kun kvalitativt (akustik: mere dæmpning). Desuden: bygning bør være robust til sommerbrug "som skolefritidsordning" | – | 40, 37 | "I SFO-lokaler, hvor der ikke er undervisning, bør der være større grad af dæmpning end i klasselokaler." |
| Klasser | – | Standard+ / Standard / BR18-krav / Minimum (renovering, dispensation; * = opfylder ikke BR18) | – | 31–32 | "Inddelingen i de to tabeller angiver krav til indeklimaet i forhold til indeklimaklasse ”Standard” og ”Standard+”." |

## 1. Designforudsætninger: personer, varme, udstyr, belysning, brugstid, profiler

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Antal personer (dimensionerende) | Klasselokale | 28 elever + 2 lærere = 30 personer | Dimensionerende ("almindelig") | 39, 55, 56 | "For et klasselokale beregnet til 28 elever, er dimensionerende forhold 28 elever og to lærere, dvs. 30 personer" |
| Dimensionerende klassetrin | Klasselokale | Udskolingsklasser dimensionsgivende | – | 56 | "For at øge robustheden vil udskolingsklasserne være dimensionsgivende for almindelige klasselokaler." |
| Areal pr. person | Klasselokale | min. 2 m² pr. person → min. 60 m² for 30 personer | – | 53 | "typisk vil sige minimum 2 m² pr person" / "tilfredsstillende dagslys på minimum 60 m²" |
| Volumen pr. person (BR18) | Klasselokale | 6 m³ pr. person (= 180 m³ / 60 m² ved 3 m loftshøjde) | BR18 | 53, 55 | "krav til et rumvolumen på 6 m³ pr person, hvilket svarer til 180 m³ eller 60 m² ved en rumhøjde på 3 m" |
| Persontæthed | Gruppearbejdsareal | Iht. indretningsplan eller 1 person pr. 2 m² | – | 57 | "I henhold til indretningsplan eller 1 person pr 2 m²" |
| Personantal varieret i parameterstudie | Klasselokale (studie) | 21, 24, 27, 30 personer | Parameterstudie | 26, 61, 74 | "Personantallet er i analysen varieret fra 21 til 30 personer." |
| Aktivitetsniveau | Alle | 1,2 met | – | 55 | "Personer kan som udgangspunkt antages at have et aktivitetsniveau på 1,2 met" |
| Varme pr. person | Alle personer (børn og voksne ens) | 143 W total, heraf 100 W tør (sensibel) varme; anvendes for ALLE personer, også børn | – | 55 | "143 W, hvoraf 100 W kan regnes at blive afgivet som tør varmeafgivelse. For skoler regnes alle personer at have denne varmeafgivelse" |
| Personvarme i klasselokale | Klasselokale | 30 · 100 W = 3.000 W | – | 56 | "28 elever og 2 lærere = 30 personer 30 · 100 W = 3.000 W" |
| Personvarme BSim (App. C) | Klasselokale (studie) | Heat Gen. 100 W/person | Simuleringsinput | 101 | "PeopleLoad: Component: Heat Gen. 100 W/person" |
| CO2-produktion | Alle | 20,4 L/h pr. person | – | 39, 55 | "Der er anvendt en CO2-afgivelse på 20,4 L/h pr. person" |
| Udstyr klasselokale | Klasselokale | 1 bærbar/tablet pr. elev + 1 stationær pc + 1 smartboard m. projektor: 28·10 W = 280 W (tablet) ELLER 28·30 W = 840 W (bærbar); + 1·30 W + 1·175 W | – | 56 | "28 ·10 W (tablet) =  280 W eller 28 ·30 W (bærbar) =  840 W 1 · 30 W =    30 W 1 · 175 W =  175 W" |
| Udstyr klasselokale (afledt sum) | Klasselokale | Afledt: 485 W (tablets) eller 1045 W (bærbare); ved 60 m² ≈ 8,1 hhv. 17,4 W/m² | Afledt | 56 | (beregnet – ikke i teksten) |
| Udstyr gruppeareal | Gruppearbejdsareal | 1 bærbar pc eller tablet pr. person | – | 57 | "1 bærbar pc eller tablet pr person" |
| Udstyr enhedsværdier (Tabel 9) | Alle | Arbejdslampe 5–15 W; bordprinter 20 W; kopimaskine 250 W; PC-fladskærm ny 25 W; printer 100 W; projektor 250 W; smartboard 175 W (standby 10 W); pc bærbar/stationær 30 W; tablet 10 W | – | 55 | "Smartboard 175 W (standby 10 W) Standard pc, bærbar/stationær 30 W Tablet 10 W" |
| Equipment BSim (App. C) | Klasselokale (studie) | Part to Air 0,5; profil som personer | Simuleringsinput | 101 | "Equipment: Component: Part to Air: 0,5" |
| Belysning, effekt (Tabel 9) | Alle | LED 4–6 W/m²; lysstofrør 6–8 W/m² | – | 55 | "Almen belysning, LED 4 -6 W/m 2 Almen belysning, lysstofrør 6 - 8 W/m 2" |
| Belysning i parameterstudie | Klasselokale (studie) | 10 W/m² manuelt; 5 W/m² manuelt; 5 W/m² dagslysreguleret | Parameterstudie | 61, 74 | "Belysning 10 W/m 2 manuelt styret, 5 W/m2 manuelt styret 5 W/m2 dagslysregulering" |
| Belysning BSim (App. C) | Klasselokale (studie) | Gen. Lighting Level 300 lux; man–fre 7.00–18.00; med regulering Desired Light Level 300 lux, uden regulering 100.000 lux | Simuleringsinput | 101, 103 | "Lighting: Component: Gen. Lighting Level: 300 lux  Time: Mandag til fredag kl. 7.00-18.00" / "Uden regulering sættes Desired Light Level til 100.000 lux" |
| Total varmelast (midlet i brugstid) | Klasselokale (studie) | ca. 43–91 W/m² gulvareal (sol+personer+udstyr+lys), midlet 8.00–15.00 | Parameterstudie | 26 | "Det totale varmetilskud vil således ligge imellem ca. 43 og 91 W/m², hvilket i alle tilfælde er højt." |
| Brugstid (tekst/eksempler) | Klasselokale | Man–fre 8.00–15.00 | – | 26, 44, 103 | "En skole benyttes mandag til fredag fra kl. 8 til kl. 15." |
| Brugstid i timer | Klasselokale | 1617 timer/år (man–fre 8–15, 6 sommerferieuger fraregnet) | – | 44 | "Dette giver en samlet brugstid på 1617 timer, der alle ligger mellem kl. 7 og kl. 18." |
| Brugstid BSim (App. C) | Klasselokale (studie) | Alle uger ekskl. uge 26–31 (ventilation dog startet op i uge 31) | Simuleringsinput | 101 | "Brugstid: Alle uger ekskl. 26 til 31. Ventilation startes dog i op uge 31." |
| Personprofil BSim (App. C) | Klasselokale (studie) | 100% 9–15, 75% i timerne 10, 12 og 14; man–fre | Simuleringsinput | 101 | "Profile: 100% 9-15, 75% i timerne 10, 12 og 14  Time: Mandag til fredag" |
| Samtidighed – almindelig | Klasselokale | 100% i undervisningstid, 50% i frikvarterer | Dimensionerende | 56 | "Der regnes som udgangspunkt med 100% samtidighed i undervisningstiden og 50% belastning i frikvartererne" |
| Samtidighed – lav | Klasselokale | 90% i undervisningstid, 45% i frikvarterer | Følsomhed (ikke dimensionerende) | 56 | "Med lav belastning er der 90% samtidighed i undervisningstiden og 45% belastning i frikvarterne." |
| Samtidighed | Gruppearbejdsareal | Høj / almindelig / lav – KUN i figur (Figur 15), ingen tal i teksten | – | 57 | "Jo mindre lokale, jo større samtidighed bør der som udgangspunkt regnes med." |
| Dimensionerende vs. lav belastning | Alle | "Almindelig" er dimensionsgivende; lav kun til illustration | – | 54 | "det vil være ”almindelig” belastning, der er dimensionsgivende" |
| Helårsbrug inkl. sommer | Alle | God praksis: samme brugstid og belastning hele året, også sommermåneder | – | 37 | "Det er god praksis at regne med samme brugstid og belastning hele året, også i sommermånederne." |
| Dimensionerende, ikke gennemsnit | Alle | Simulér dimensionerende forhold | – | 36 | "Det vil derfor være de dimensionerende forhold, der benyttes i simuleringerne og ikke forhold der svarer til en gennemsnitlig brug." |

## 2. Ventilation og CO2

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| CO2-koncentration | Klasselokale + gruppeareal | ≤ 1000 ppm (Standard+), ≤ 1000 (Standard), ≤ 1000 (BR18), ≤ 1200* (Minimum); ved udeniveau 400 ppm | Std+/Std/BR18/Min | 34, 35 | "CO2-koncentration i ppm3 ≤ 1000 ≤ 1000 ≤ 1000 ≤ 1200*" / "3 Ved udeniveau på 400 ppm" |
| CO2 over ude (afledt) | Klasselokale + gruppeareal | Afledt: 600 ppm over ude (Std/Std+/BR18), 800 ppm over ude (Min) | Afledt | 34, 39 | "De opstillede grænser for CO2-koncentrationer er med udgangspunkt i en CO2-koncentration i udeluften på 400 ppm." |
| CO2 – gyldighedsperiode | Klasselokale | Hele brugstiden ved dimensionerende forhold; overskridelser tilladt uden for dimensionerende brug | – | 39 | "Krav til CO2-koncentrationen skal overholdes i hele brugstiden ved dimensionerende forhold." |
| Luftmængde pr. person | Klasselokale + gruppeareal | ≥ 9,4 L/s (Std+), ≥ 9,4 (Std), – (BR18 tomt), ≥ 7,1* (Min) | Std+/Std/BR18/Min | 34, 35 | "Luftmængde i L/s pr person ≥ 9,4 ≥ 9,4  ≥ 7,1*" |
| Tabel 6 luftmængder vs. CO2 | Klasselokale (30 pers.) / 10 pers. | 900 ppm: 11,3 L/s/pers, 1224 m³/h (30 p), 408 m³/h (10 p); 1000 ppm: 9,4 / 1020 / 340; 1100 ppm: 8,1 / 874 / 291; 1200 ppm: 7,1 / 765 / 255 | – | 40 | "900 ppm 11,3 1224 408 1000 ppm 9,4 1020 340 1100 ppm 8,1 874 291 1200 ppm 7,1 765 255" |
| Tommelfingerregel | Klasselokale | 1000 m³/h ≈ 1000 ppm ved 30 personer; let bygning kræver > 1000 m³/h ved 30 personer for termisk komfort | – | 63 | "1000 m³/h svarer til at kunne holde 1000 ppm i CO2-koncentration ved 30 personer. I en let bygning skal der ventileres med mere end 1000 m³/h" |
| Luftmængde pr. m² | – | IKKE angivet i vejledningen | – | – | – |
| Termisk dimensionerende | Klasselokale | Termisk indeklima er dimensionerende for luftmængder | Kvalitativt | 63 | "Det termiske indeklima er dimensionerende for luftmængder både med og uden køling af luften." |
| Historiske krav (Tabel 1) | Skoler | 1990'erne 5,0 L/s pr. person; 2020'erne maks 1000 ppm / 9,4 L/s pr. person | Historisk | 8 | "Ventilation med tilførsel af 5,0 L/s pr person Krav til maks CO2-koncentration på 1000 ppm  9,4 L/s pr person" |
| Maks luftmængde i studie | Klasselokale (studie) | 700, 1000, 1300, 1600 m³/h; 700/1000 svarer til 9,4 L/s/pers ved 21/30 pers. | Parameterstudie | 61, 73 | "De to laveste værdier passer med kravet på 9,4 l/s pr. pers. ved henholdsvis 21 og 30 personer." |
| VAV-regulering i studie | Klasselokale (studie) | VAV 25%–100%; VAV-faktor 4 | Simuleringsinput | 73, 102 | "Ventilationen styres som VAV 25%-100%." / "omregnes til m³/s ved VAV-faktor på 4" |
| Ventilation BSim (App. C) | Klasselokale (studie) | SEL 1,8 kJ/m³ (total eff. 0,75, 675 Pa); Max Heat Rec 0,8; Max Moist Rec 0,6; Max Power (Heating) 20 kW; Setp. Indoor Air 22 °C sommer / 21 °C vinter; start kl. 6.00 | Simuleringsinput | 101, 102, 103 | "Setp. Indoor Air er sat til 22 °C om sommeren og 21 °C om vinteren." / "Da ventilationen startes kl. 6.00" |
| Trækrisiko (DR) | Klasselokale + gruppeareal | ≤ 15% (Std+), ≤ 20% (Std), ≤ 20% (BR18), ≤ 25%* (Min) – kan ikke beregnes i BSim | Std+/Std/BR18/Min | 34, 39 | "Trækrisiko/draught rate i %2 ≤ 15 ≤ 20 ≤ 20 ≤ 25*" / "Beregning af trækrisiko kan ikke foretages med bygningssimulerings-programmer som BSim." |
| VAV min-luftmængde ved trækvurdering | Klasselokale | f.eks. 20% af maks. luftmængde | – | 39 | "minimum luftmængde (f.eks. 20 % af maksimal luftmængde)" |
| Relativ fugtighed | Klasselokale + gruppeareal | ≥ 20% (Std+, Std), overholdes 98% af brugstiden; typisk < 60% (kvalitativt) | Std+/Std | 34, 38, 17 | "Den angivne minimumsluftfugtighed skal overholdes 98% af brugstiden." |

## 3. Infiltration / tæthed

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Infiltration BSim (App. C) | Klasselokale (studie) | Basic AirChange 0,08 h⁻¹; profil 50% kl. 1–24, 100% kl. 8.00–16.00 hverdage, 50% weekend; hele året | Simuleringsinput (ikke et krav) | 101 | "Infiltration: Component: Basic AirChange: 0,08 h ⁻¹  Profile: 50% 1-24, 100% kl. 8.00-16.00 hverdage  50% weekend  Time: Hele året" |
| Tæthedskrav (krav) | – | Intet kvantitativt krav i vejledningen | – | – | – |

## 4. Temperaturkriterier, opvarmning, køling

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Op. temp. sommer (maj–sep) | Klasselokale | 22,0–25,5 (Std+); 22,0–26,0 (Std); BR18 ≤ 26; 22,0–26,5* (Min) | Std+/Std/BR18/Min | 34 | " - sommer (maj – september) 22,0 – 25,5  22,0 – 26,0  22,0 – 26,5*" |
| Op. temp. overgang (apr, okt) | Klasselokale | 21,0–25,5 (Std+); 21,0–26,0 (Std); BR18 ≤ 26; 21,0–26,5 (Min, uden *) | Std+/Std/BR18/Min | 34 | " - overgang (april og oktober) 21,0 – 25,5  21,0 – 26,0  21,0 – 26,5" |
| Op. temp. vinter (nov–mar) | Klasselokale | 21,0–24,5 (Std+); 21,0–24,5 (Std); BR18 ≤ 26; Min: tomt (= kan ikke fraviges) | Std+/Std/BR18/Min | 34, 32 | " - vinter (november – marts) 21,0 – 24,5  21,0 – 24,5" / "I felter uden tekst kan kravet ikke fraviges" |
| Op. temp. sommer/overgang | Gruppeareal | Som klasselokale | Std+/Std/BR18/Min | 35 | " - sommer (maj – september) 22,0 – 25,5  22,0 – 26,0  22,0 – 26,5*" |
| Op. temp. vinter | Gruppeareal | 21,0–24,5 (Std+); 21,0–24,5 (Std); Min 21,0–25,0 | Std+/Std/Min | 35 | " - vinter (november – marts) 21,0 – 24,5  21,0 – 24,5  21,0 – 25,0" |
| BR18 øvre grænse | Klasselokale + gruppeareal | ≤ 26 °C, toleranceoverskridelser tælles for hele året | BR18 | 34, 35 | "Operativ temperatur i °C   ≤ 261" / "1Toleranceoverskridelser tælles for hele året" |
| Evalueringsgrundlag | Alle | Timemiddel af operativ temperatur ("TopMean" i BSim), alle 8760 timer, kalenderår 2010 | – | 36 | "I BSim hedder middeltemperaturen ”TopMean”." / "Simuleringerne udføres på timebasis for alle årets 8760 timer for kalenderåret 2010" |
| Tolerance sommer+overgang (apr–okt) | Alle rumtyper og klasser | Maks 100 timer > øvre grænse; maks 25 timer > øvre grænse + 1 °C | Alle | 37 | "- timer med overskridelse af øvre temperaturgrænse  Maks 100 timer - timer med overskridelse af øvre temperaturgrænse + 1 °C Maks 25 timer" |
| Tolerance vinter (nov–mar) | Alle rumtyper og klasser | Maks 50 timer > øvre grænse; maks 10 timer > øvre grænse + 1 °C | Alle | 37 | "Vinterperiode (november – marts) - timer med overskridelse af øvre temperaturgrænse Maks 50 timer - ... + 1 °C Maks 10 timer" |
| Tolerance andel | Alle | ca. 5% af brugstiden | – | 37 | "Toleranceoverskridelserne svarer til ca. 5% af brugstiden for hele året." |
| Reduktion ved fraregnet sommerferie | Alle | −8 timer (øvre grænse) og −3 timer (+1 °C) pr. fraregnet uge; vinter uændret | – | 38 | "skal toleranceoverskridelsen for sommer- og overgangsperioden nedsættes med henholdsvis 8 timer og 3 time pr uge der tages ud" |
| Tabel 5 – 2/4/6 uger fraregnet | Alle | Apr–okt: 84/68/52 timer (øvre), 19/13/7 timer (+1 °C); nov–mar: 50/50/50 og 10/10/10 | – | 38 | "- timer med overskridelse af øvre temperaturgrænse  84 68 52 - timer med overskridelse af øvre temperaturgrænse + 1 °C 19 13 7" |
| Sommerferie-præsentation | Alle | Beregning uden sommerferie skal vises sammen med beregning med hele sommeren | – | 38 | "Resultaterne af en beregning uden brugstid i sommerferien bør altid præsenteres sammen med beregninger, hvor hele sommeren er medtaget i brugstiden" |
| Studiets evalueringsmål | Klasselokale (studie) | Antal timer over 26 °C og 27 °C (Standard) | Parameterstudie | 61, 62 | "antallet af timer over 26°C og 27°C, som mål for om det termiske indeklima er acceptabelt" |
| Nedre grænse / varmeanlæg | Alle | Varmesystem dimensioneres til minimumtemperatur i 98% af brugstiden | – | 37 | "Varmesystemet i en bygning dimensioneres til at opretholde de angivne minimumtemperaturer i 98% brugstiden." |
| Opvarmning BSim (App. C) | Klasselokale (studie) | MaxPow 100 W/m²; Design Temp −12 °C; Te Min 17 °C; alm. brug 6.00–18.00, ellers natsænkning (18 eller 21 °C) | Simuleringsinput | 101, 103 | "Heating: Component: MaxPow 100 W/m²  Profile: Design Temp:  -12 °C  Te Min   17 °C  Time: Alm. brug 6.00 til 18.00, ellers natsænkning" |
| Natsænkning | Klasselokale (studie) | 18 °C eller 21 °C (HeatCoolCtrl setpoint uden for brugstid) | Parameterstudie | 61, 74, 103 | "Natsænkning 18°C og 21°C" |
| Kold start | Klasselokale (studie) | Setpunkt 21 °C kl. 6–9 (1 °C under "anbefalede minimum på 22 °C"); ingen effekt på timer > 26 °C | Parameterstudie | 103, 64 | "Ved kold start tillades setpunktet at være 1 °C lavere ved elevernes ankomst end det anbefalede minimum på 22 °C." |
| Mekanisk køling BSim (App. C) | Klasselokale (studie) | Cooling Coil Max Power −100 kW; Setp. Cooling 24,5 °C; afsat køleeffekt 41–107 W/m²; COP køleflade 3 | Simuleringsinput | 102, 103 | "Setp. Cooling er fastsat til 24,5 °C" / "varierer imellem 41 og 107 W/m²" |
| Køling – anbefaling | Klasselokale 28 elever | Mekanisk køling "stort set altid nødvendigt", især let byggeri | Kvalitativt | 62 | "Mekanisk køling er stort set altid nødvendigt for at kunne etablere et godt termisk indeklima i et klasselokale til 28 elever" |
| Andel løsninger der opfylder | Klasselokale (studie) | 42% af 44.293 simuleringer opfylder Standard (timer > 26/27 °C) | Parameterstudie | 62 | "Af de 44.293 simuleringer opfylder 42% krav til antal timer over 26°C og 27°C." |
| Børns optimum | Klasselokale | Børn ofte godt ved 20–21 °C; performance 100% ved 22 °C, 95% ved 23,5 °C, 90% ved 25,5 °C | Baggrund | 22, 23 | "Børn befinder sig ofte godt ved 20-21°C" |

## 5. Simuleringsopsætning (vejr, periode, venting, natkøling, solafskærmning, kritisk rum)

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Vejrdata | Alle | DRY2013 (BSim: Danmark_2013.dry), kalenderår 2010 | – | 36, 101 | "benyttes vejrdata for det danske design-reference-år DRY2013, og der simuleres for kalenderåret 2010" |
| Periode / tidsskridt | Alle | Timebasis, alle 8760 timer | – | 36 | "Simuleringerne udføres på timebasis for alle årets 8760 timer" |
| Valg af rum | Alle | Kritiske eller typiske rum, repræsentative for dimensionering; dækkende for alle rum med fast ophold | Kvalitativt | 36, 92 | "Rummene vælges ud fra, at de enten er kritiske eller typiske rum for bygningen." |
| Interne laster | Alle | Som i afsnit "Skolens arealer og indeklimakrav" (s. 51 ff.) medmindre andet aftales | – | 36 | "med interne belastninger som opstillet i afsnittet ”Skolens arealer og indeklimakrav” på side 51, medmindre andet specifikt aftales" |
| Natkøling – anbefaling | Klasselokale | Natkøl kun ned til 21–22 °C | – | 64 | "Det anbefales, at der kun natkøles indtil temperaturen i lokalet når ned på 21°C - 22°C" |
| Natkøling BSim (App. C) | Klasselokale (studie) | 0/25/100% af luftmængde (App. C skriver "0, 33% og 100%" → Part of nom. flow 0, 1, 4); Top − Te > 3 °C; Top − Setp. > 2 °C; Min Inlet Air 16 °C; køleflade deaktiveret; sommer kl. 20.00–05.00 | Simuleringsinput | 61, 102, 103 | "Variationerne 0, 33% og 100% omregnes til 0, 1 og 4 i Part of nom. flow" / "Top - Te > 3 °C  Top - Setp. > 2 °C  Min Inlet Air 16 °C" / "Aktiv i sommerperioden i tidsrummet 20.00 til 05.00" |
| Naturlig ventilation / venting | Alle | Ingen BSim-værdier. Trækrisiko under 18 °C udetemp.; manuelle opluk betjenes for sent (over 25 °C og 1500 ppm) og kun når personer er til stede | Kvalitativt / erfaringstal | 79 | "Risiko for træk, særligt når udetemperaturen er under 18°C" / "Manuelle opluk betjenes for sent (over 25°C og 1500 ppm)" |
| Manuel vinduesåbning i klasselokaler | Klasselokale | Skal "nøje overvejes", hvis overhovedet | Kvalitativt | 51 | "hvis det overhovedet skal indgå for klasselokaler" |
| Solafskærmningstid vs. brugstid | Klasselokale + gruppeareal | ≤ 15% (Std+), ≤ 20% (Std), "Tilfredsstillende" (BR18), ≤ 25% (Min) – for brugstid kl. 7–18; eksempel: 242 h / 323 h af 1617 h | Std+/Std/BR18/Min | 34, 44 | "Solafskærmningstid i forhold til brugstid i %7 ≤ 15 ≤ 20 Tilfreds-stillende ≤ 25" |
| Vægtning af afskærmningstimer | Alle | Udsynsklasse 0: 1,00; 1: 0,95; 2: 0,80; 3: 0,60; 4: 0,15 | – | 45 | "Afskærmning med blokeret udsyn 0 1,00 ... Afskærmning med bedst udsyn 4 0,15" |
| Indvendig blændingsafskærmning | Alle | Indgår IKKE i termisk simulering | – | 46 | "En indvendig manuel styret afskærmning, der alene benyttes mod blænding, medregnes ikke ... ligesom den heller ikke indgår i simuleringerne af det termiske indeklima." |
| Styring af solafskærmning | Alle | Automatisk styring anbefales (også uden for brugstid) | Kvalitativt | 46, 63 | "Det anbefales, som udgangspunkt altid at benytte automatisk styring af solafskærmningen" |
| Solafskærmning BSim (App. C) | Klasselokale (studie) | Shading Coeff 0,2; Max Wind 10 m/s; udvendig; Shade Close/Open kalibreret til 15/20/25% af brugstid (8–15), anvendt 7–18; uden for: 5000 lux / 4500 lux | Simuleringsinput | 101, 103, 74 | "Shading.: Component: Shading Coeff: 0,2  Max. Wind  10 m/s" / "anvendes hhv. 5000 lux og 4500 lux" |
| Øvrige studie-inputs (App. C) | Klasselokale (studie) | BSim 7.20.6.22; brutto 63 m², netto 58,8 m²; karmfaktor 0,85; karm U 1,55; g 0,37/0,51; glas-gulv 10–25%; udhæng 0–1,5 m; tung ydervæg U 0,26, loft 0,35; let ydervæg U 0,18, loft 0,11; indv. vægge og gulv adiabatiske; energifaktor varme 0,85, el 1,9 | Simuleringsinput | 101–103 | "Geometri: Bruttoareal:  63 m²  Nettoareal:  58,8 m²" |
| Årligt energibehov (studie) | Klasselokale (studie) | ca. 21–71 kWh/m² | Parameterstudie | 27 | "spænder fra cirka 21 til 71 kWh/m²" |
| Følsomhed timer > 26 °C | Klasselokale (studie) | Køling 24%, maks luft 17%, termisk masse 14%, natkøling 9%, orientering 8%, solafsk. 7%, personer 7%, belysning 4%, glas-gulv 3%, g 3%, udhæng 1%, natsænkning 1%, kold start 0% | Parameterstudie | 75 | "Køling 24% 5% Maks. luft 17% 25% Termisk masse 14% 8%" |
| Orientering | Klasselokale | Sydvendt uegnet til klasselokaler; nord mindst krævende | Kvalitativt | 63 | "Sydvendte orienteringer egner sig ikke  til klasselokaler." |

## 6. Dagslys (kort)

Korrigeret glas/gulv ≥ 12% (Std+) / ≥ 10% (Std, BR18) / ≥ 8%* (Min), glas under 55 cm tælles ikke med i klasselokaler, eller ≥ 300 lux på halvdelen af det relevante areal i halvdelen af dagslystimerne (s. 34, 42: "Korrigeret glas/gulv i %5  ≥ 12 ≥ 10 ≥ 10 ≥ 8*"); elektrisk belysning ≥ 500 lux (Std+) / ≥ 300 lux (Std) (s. 34).

## Uklarheder og uoverensstemmelser

1. **Brugstid**: teksten bruger 8.00–15.00 (s. 26, 44, 103), men personprofilen i App. C er "100% 9-15, 75% i timerne 10, 12 og 14" (s. 101), og infiltrationsprofilen bruger 8.00–16.00. Varme og ventilation kører 6.00–18.00, og belysningen 7.00–18.00.
2. **Sommerferie**: tekstens anbefaling er helårsbrug (s. 37), men studiet i App. C fraregner uge 26–31 (6 uger), og 1617-timers-eksemplet fraregner også 6 uger. Fraregnes uger, gælder Tabel 5 (s. 38).
3. **Tolerancetimer**: note 1 siger "tælles for hele året", men Tabel 4 deler op i apr–okt og nov–mar. Det står ikke eksplicit, om timerne kun tælles i brugstiden. Vejledningen siger "ca. 5% af brugstiden" (s. 37), hvilket tyder på det.
4. **Nedre temperatur**: tabellerne har 22 °C om sommeren og 21 °C om vinteren/i overgangen. App. C kalder 22 °C "det anbefalede minimum" og bruger ventilationssetpunkt 22/21 °C (sommer/vinter). Der er ikke angivet et egentligt setpunkt for varmeanlægget, kun natsænkning 18/21 °C.
5. **Natkøling**: Tabel 10 og 11 siger 0/25/100%, mens App. C siger "0, 33% og 100%". Med VAV-faktor 4 og Part of nom. flow 1 svarer det til 25%.
6. **Infiltration 0,08 h⁻¹** er en studieforudsætning, ikke et krav, og er meget lav. Vejledningen har intet krav til tæthed.
7. **Vinter, Minimum** er tomt for klasselokaler (dvs. kan ikke fraviges), men 21,0–25,0 for gruppeareal.
8. **Varme pr. person**: 100 W sensibel (143 W total) gælder både børn og voksne. Der er ingen separat børneværdi.
9. **W/m² for udstyr** er ikke angivet. Kun W pr. enhed og pr. klasse; omregning til W/m² er afledt.
10. **Luftmængde pr. m²** og krav for SFO, faglokaler, gymnastik og kontor findes ikke. For kontorer henvises til "Branchevejledning for indeklimaberegninger".
11. Samtidighedsprofilerne (Figur 13 og 15) findes kun som grafik. Kun procenterne for klasselokale (100/50, 90/45) står i teksten.
