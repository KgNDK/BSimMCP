# Branchevejledning for indeklima – Nybyggeri og Renovering (BVI 2.0, 2025): kvantitative værdier til en BSim-modeltjekker

Kilde: `nybyg.txt`, tekst udtrukket af PDF'en (232 sider).
**Sidehenvisninger:** "Side" er PDF-siden (markøren `=== side N ===`). Den trykte sidenummerering står i parentes:
- hoveddel: trykt side = PDF-side − 3 (fx PDF 55 = trykt s. 52)
- appendiks: trykt appendiksside = PDF-side − 95 (fx PDF 101 = app. s. 6)

Citaterne er ordrette fra den udtrukne tekst (orddeling ved linjeskift er fjernet).

Klasser: Bolig har **Renovering / Standard / Skærpet**. Erhverv har **Minimum / Renovering / Standard / Skærpet**. Vejledningen bruger ikke I/II/III/IV direkte. Appendiks J mapper til DS/EN 16798-1-kategorier (se afsnit 9).

**Rumtyper, der IKKE dækkes:** undervisningsrum (klasserum og grupperum), auditorier og skoler henvises til *Branchevejledning for indeklima i skoler (2021)*. Daginstitutioner hører under erhverv (Tabel 1). De har ingen egne krav ud over personbelastning og CO2-afgivelse pr. barn (se afsnit 2).

---

## 1. Bygningstype → regelsæt

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Undervisningsrum | Klasserum/grupperum | Henvises til skolevejledningen | – | 8 (s.5) | "For undervisningsrum (klasserum og grupperum) henvises til Branchevejledning for indeklima i skoler (2021)." |
| Opdeling bolig/erhverv | Bolig: enfamiliehuse, rækkehuse, pleje- og døgninstitutioner, kollegier, hotelværelser, vandrehjem m.fl.; Erhverv: kontor, skoler¹, daginstitutioner, sygehuse, butikker m.fl. | Tabel 1 | – | 13 (s.10) | "Pleje- og døgninstitutioner … Kollegier … Hotelværelser" (bolig) / "Daginstitutioner og skolefritidsordninger" (erhverv) |
| Klasse Minimum (erhverv) | Rum uden fast personophold | Kun kantiner, te-køkkener, gangområder o.l. | Minimum | 53 (s.50) | "Indeklimaklasse Minimum kan alene benyttes i rum, hvor der ikke er fast personophold … fx i kantiner, te-køkkener og gangområder." |
| Klasse Standard (erhverv) | Kontor, møderum, samlingslokaler | – | Standard | 54 (s.51) | "Indeklimaklasse Standard omfatter kontorer, møderum, samlingslokaler og øvrige arbejdsrum" |
| Skærpet (bolig) | Boliger hvor beboere ikke selv kan regulere; boliger uden manuel udluftning | – | Skærpet | 28 (s.25) | "Skærpet skal også anvendes til boliger uden mulighed for manuel udluftning." |

---

## 2. Interne belastninger og brugstid (designforudsætninger)

### 2a. Bolig – dokumentation af BR18 (SBi-213 / Sommerkomfort-forudsætninger, gælder også for BSim)

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Personbelastning | Bolig (BR-dok.) | 1,5 W/m², kl. 0–24, konstant | Alle | 102 (app. s.7) | "Personer1 Kl. 0-24 (ens hele døgnet) 1,5 W/m2" |
| Udstyrsbelastning | Bolig (BR-dok.) | 3,5 W/m², kl. 0–24, konstant | Alle | 102 (app. s.7) | "Udstyr Kl. 0-24 (ens hele døgnet) 3,5 W/m2" |
| Belysning | Bolig (BR-dok.) | Nævnes ikke separat. 3,5 W/m² er det eneste udstyrstal | – | 102 | – |
| Brugstid | Bolig | Hele tiden (8760 h) | Alle | 101 (app. s.6) | "En bolig anses for at være i brug hele tiden" |
| Note om små rum | Bolig < ca. 30–35 m² | 1,5 W/m² undervurderer. En person afgiver ~100 W | – | 102 | "For rumstørrelser under ca. 30–35 m² bliver den interne personbelastning i Sommerkomfort undervurderet … en person reelt afgiver omkring 100 W i sensibel varme." |
| Eksempel A1 | Lejlighed | Personer 1,5 W/m², udstyr 3,5 W/m², mek. vent. 0,38 L/s/m², kl. 0–24 hele året | – | 103 (app. s.8) | "Interne belastninger Aktiv hele året kl. 0.00-24.00 Personer = 1,5 W/m2 Udstyr = 3,5 W/m2" |

### 2b. Bolig – "reelle forudsætninger" (supplerende, ikke BR-dokumentation), app. A.7

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Varme pr. person, dag | Bolig (alle typer) | 100 W/person | – | 131 (app. s.36) | "Personer, dagtimer … 100 W/person" |
| Varme pr. person, nat | Bolig | 80 W/person | – | 131 | "Personer, nat … 80 W/person" |
| Antal personer | Bolig | = antal senge. Mindst ét soverum med 2 personer (undtagen studie-/kollegieboliger) | – | 131, 40 (s.37) | "Antal af personer fastlægges iht. antallet af senge i boligen" / "Der skal altid være minimum 1 soverum med 2 personer på nær i studieboliger eller kollegier" |
| Udstyr+belysning | Køkken/alrum (og kollegieværelse med køkken) | 10 W/m² eller min. 350 W | – | 132 (app. s.37) | "Køkken/alrum eller kollegieværelse med køkken og værelse i et rum (Belysning, komfur, køl/frys, PC, TV ol.) 10 W/m² eller min. 350 W" |
| Udstyr+belysning | Stue | 5 W/m² eller min. 100 W | – | 132 | "Stue (Belysning, PC/bærbar, TV ol.) 5 W/m² eller min. 100 W" |
| Udstyr+belysning | Soverum / kollegieværelse uden køkken | 6 W/m² eller min. 60 W | – | 132 | "Soverum eller kollegieværelse uden køkken (Belysning, PC/bærbar, TV ol.) 6 W/m² eller min. 60 W" |
| Tilstedeværelse | Kollegieværelse | 100 % af tiden | – | 134 (app. s.39) | "det antages, at de er tilstede i boligen i 100% af tiden" |
| Profiler | Familiebolig, kollegie, ældrebolig, plejebolig | Timeprofiler (hverdag/weekend) **kun som grafer**. Talværdier er ikke med i tekstudtrækket | – | 133–136 | (diagrammer "Soverum - Hverdage" osv.) |
| Evalueringsperiode | Bolig, reelle forudsætninger | Hele året, i timer hvor personer er hjemme | – | 131 | "Evalueres hele året i de timer hvor personer er hjemme." |
| Fugtafgivelse | Person (bolig) | 56 g/h ved 1,2 met | – | 140–141 (app. s.45–46) | "Fugtbelastningen kan fastsættes til 56 g/time ved 1,2 met" |

### 2c. Erhverv (kontor, møde, kantine, konference, daginstitution), app. G

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Tør varme pr. person | Erhverv (siddende, 1,2 met) | 100 W (anbefalet minimum) | Alle | 57 (s.54), 194 (app. s.99) | "Personer regnes at have en tør varmeafgivelse på 100 W … 100 W anbefales som minimum, men bør øges ved højere aktivitetsniveauer." |
| Aktivitetsniveau | Kontor siddende / stående | 1,2 met / 1,4 met. Fysisk arbejde ca. 2,0 met | – | 194 | "Aktivitetsniveauet for siddende kontorarbejde er 1,2 met … For stående personer … 1,4 met." |
| Tør varme pr. barn | Børnehave/vuggestue | 60 W pr. barn ved 1,6 met | – | 195 (app. s.100) | "I børnehaver og vuggestuer kan der regnes med en tør varmeafgivelse på 60 W per barn ved et aktivitetsniveau på 1,6 met." |
| Personer pr. areal | Kontor til flere personer | 5–10 m² pr. arbejdsplads (inkl. gangarealer i lokalet), hvis der ikke er indretningsplan | – | 198 (app. s.103) | "alternativt kan antages 5 – 10 m² pr arbejdsplads i arbejdslokalet inkl. gangarealer i lokalet." |
| Personer | Kontor 1–2 personer | Fra indretningsplaner (intet arealtal) | – | 197 | "Antal arbejdspladser fastlægges ud fra indretningsplaner" |
| Personer pr. areal | Mødelokale | 2–3 m² pr. person (hvis antal stole ikke kendes) | – | 199 (app. s.104) | "alternativt kan antages 2 – 3 m² pr person" |
| Personer pr. areal | Kantine | 2–3 m² pr. person | – | 200 (app. s.105) | "alternativt kan antages 2 – 3 m² pr person" |
| Personer pr. areal | Konferencerum | 2–3 m² pr. person | – | 202 (app. s.107) | "alternativt kan antages 2 – 3 m² pr person" |
| Udstyr min. | Arbejdsstation | ≥ 80 W pr. arbejdsstation | – | 195 | "Den samlede effektafgivelse per arbejdsstation bør ikke regnes lavere end 80 W." |
| Belysning | Almen, LED | 4–6 W/m² | – | 195 | "Almen belysning, LED 4 -6 W/m2" |
| Belysning | Almen, lysstofrør | 6–8 W/m² | – | 195 | "Almen belysning, lysstofrør 6 - 8 W/m2" |
| Udstyr (eksempler) | – | Std. pc 30 W; ny fladskærm 25 W; beregnings-pc 60–100 W; arbejdslampe 5–15 W; projektor 250 W; storskærm i mødelokale 50–300 W; kopimaskine 250 W; printer 100 W; bordprinter 20 W; smartboard 175 W (standby 10 W); tablet 10 W | – | 195 | "Standard pc, bærbar/stationær 30 W" … "Projektor 250 W" |
| Udstyr | Mødelokale | Bærbar til mindst halvdelen af deltagerne + 1 projektor/storskærm (≤ 14 pers.) eller ≥ 2 (≥ 15 pers.) | – | 199 | "Bærbar pc til minimum halvdelen af brugerne … Mødelokaler optil 14 personer: Én almindelig projektor / storskærm" |
| Samtidighedsprofiler | Kontor 1–2 pers., kontor flere pers., mødelokale, kantine, konference | "Almindelig" og "Intensiv" brug, Tabel G.3/G.5/G.7/G.9/G.14. **Timeværdierne er ikke med i tekstudtrækket (figurer)** | – | 197–202 | "Tabel G.5. Dimensionerende samtidigheder … Almindelig brug Intensiv brug" |
| Samtidighed kontor | Kontor flere pers. | 80 % samtidighed nævnes (CO2 1150 ppm ved fuld belastning) | – | 198 | "Dimensionering efter 80% samtidighed vil medføre, at CO2-koncentrationen vil nå 1150 ppm ved fuld belastning." |
| Intensiv vs. almindelig | Kontor flere pers. | +25 % person- og udstyrsbelastning | – | 180 (app. s.85) | "For kontorer til flere personer vil det fx betyde, at person- og udstyrsbelastningen øges med 25%." |
| Mødelokale-mix | Mødelokale | fx almindelig brug 3 dage/uge + intensiv 2 dage/uge | – | 199 | "almindelig samtidighed 3 dage om ugen og intensiv brug 2 dage om ugen" |
| Kantine CO2 | Kantine | Klasse Minimum for CO2 er tilladt, men så kræves 100 % belastning i 2 timer | Minimum | 200 | "kan Indeklimaklasse "Minimum" benyttes for CO2-belastning alene. Dog kræves der i dette tilfælde, at der benyttes 100% belastning i to timer." |
| Samtidighed over året | Alle erhvervsrum | Samme hele året, også om sommeren | – | 196 (app. s.101), 167 | "For alle rumtyper anvendes samme samtidigheder hele året." / "Det er god praksis at regne med samme brugstid og belastning hele året, også i sommermånederne." |
| Dimensionerende vs. gennemsnit | Erhverv | Brug dimensionerende belastninger, ikke gennemsnitlige | – | 57 (s.54) | "Det skal derfor være de dimensionerende forhold, der benyttes i simuleringerne og ikke forhold der svarer til en gennemsnitlig brug." |
| Typisk samlet varmebelastning | Kontor/mødelokale | ca. 40 til knap 100 W/m² i brugstiden (personer+udstyr+lys+sol). Søjlediagrammets enkeltværdier er ikke udtrukket | – | 88 (s.85) | "De termiske belastninger i brugstiden varierer fra omkring 40 W/m2 op til knap 100 W/m2" |
| Brugstid (eksempler) | Kontor | Fx man–fre kl. 8–16 eller 8–17 (2.349 h/år). Ingen fast normbrugstid | – | 56 (s.53), 185 | "uanset om bygningen benyttes fra kl. 0 til kl. 24 eller fra kl. 8 til kl. 16" / "Kontorets brugstid er mandag til fredag fra kl. 8 til kl. 17 … 2.349 timer pr. år" |
| Fiktiv brugstid | Skæv brugstid | Simulér også fx kl. 7–17 og dimensionér efter worst case | – | 167 (app. s.72) | "en fiktiv brugstid fx fra kl. 7-17. Anlæg dimensioneres så efter worst case." |
| CTS-setback | Erhverv | Setpunktforskydning uden for brug bør ikke forekomme, hvis den ikke er i projektforudsætningerne | – | 90 (s.87) | "en forskydning af setpunkter, når rummet ikke anvendes – et forhold der sjældent indgår i projekteringsforudsætninger for indeklima og derfor ikke bør forekomme." |

---

## 3. Ventilation / atmosfærisk indeklima

### 3a. Bolig

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Min. udeluft | Bolig | 0,3 L/s/m² | Renovering | 39 (s.36) | Tabel 11: "Minimum1 i L/s pr. m2 … 0,3" |
| Min. udeluft | Bolig | **Enten** 0,30 L/s/m² **eller** 5 L/s pr. person | Standard | 39 | "Enten 0,30 eller 5" |
| Min. udeluft | Bolig | **Både** 0,30 L/s/m² **og** 7 L/s pr. person | Skærpet | 39 | "Både 0,30 og 7" |
| Reduceret drift | Bolig ikke i brug | 0,15 L/s/m² tilladt (BR18 §443). Skal så også reduceres i termiske beregninger | – | 39, 150 (app. s.55) | "BR18 giver mulighed for 0,15 l/s pr. m² i en længere periode over døgnet, hvis boligen ikke er i anvendelse" |
| Mek. vent. minimum | Bolig | ≥ 0,30 L/s/m² opvarmet etageareal | BR18 | 110 (app. s.15) | "Den mekaniske ventilation i beboelsesrum og for hele boligen skal mindst være 0,30 l/s pr. m² opvarmet etageareal [BR18]." |
| Mek. vent. i termisk beregning | Bolig | Basisluftmængde. Forceret emhætte og fugtstyring medregnes ikke | – | 30 (s.27), 110 | "Forceret drift af emhætter og fugtstyring skal ikke medregnes i den mekaniske ventilation, når der regnes på termisk indeklima." |
| Eksempel kritisk rum | Soveværelse | 10 L/s / 15,1 m² = 0,66 L/s/m² (5 L/s/person × 2) | – | 110 | "10 L/s / 15,1 m2 = 0,66 L/s pr. m2" |
| Eksempel hele bolig | Bolig 66,5 m² | 35 L/s / 66,5 m² = 0,53 L/s/m² | – | 111 | "qm = 35 l/s / 66,5 m2 = 0,53 L/s pr. m2" |
| Uden bypass | Bolig | q_m,red = q_m × (1 − η). Fx 0,35 → 0,05 L/s/m² ved η = 0,85 | – | 112 (app. s.17) | "𝑞𝑚,𝑟𝑒𝑑𝑢𝑐𝑒𝑟𝑒𝑡 = 𝑞𝑚 × (1 − 𝜂)" |
| Bypass-effekt | Bolig | Rumtemperatur 4–5 °C højere uden bypass | – | 112 | "rumtemperaturen i varme perioder kan være 4-5°C højere, når man sammenligner en case med og uden mulighed for by-pass" |
| RH vs. luftmængde | Soveværelse, vinter | Uden entalpiveksler: andel af tiden med RH ≥ 25 % falder fra 99,6 % (3,2 L/s/pers) til 79,1 % (10 L/s/pers) | – | 141 (app. s.46) | "10,0 l/s pr. person 94,0% 79,1% 100% 100%" |
| Filter | Bolig | ≥ ePM1 50 % | Skærpet | 39 | "Filterkvalitet - - ≥ ePM1 50%" |
| Emhætte (luftmængde) | Køkken | 0–40 cm: ≥ 60 / ≥ 60 / ≥ 75 L/s; 40–80 cm: ≥ 65 / ≥ 65 / ≥ 90 L/s; ≥ 80 cm: ≥ 100 / ≥ 100 / ≥ 120 L/s; eller effektivitet 60 / 65 / 70 % | Renov./Std./Skærpet | 39 | "Afstand til kilde 0-40 cm … ≥ 60 … ≥ 75" |
| Radon | Bolig | 100 Bq/m³ | Alle | 39 | "Radon-niveau i Bq/m3 100 100 100" |
| CO2 | Bolig | **Intet ppm-krav for bolig.** 5 L/s/person er "sat ud fra et CO2-hensyn" | – | 150 | "Kravet på 5 L/s pr. person er sat ud fra et CO2-hensyn." |
| Ventilationseffektivitet | Bolig | 1 (fuld opblanding) | – | 150 | "svarende til en ventilationseffektivitet på 1 (opblandingsventilation)" |

### 3b. Erhverv

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| CO2 maks. (absolut, ude = 400 ppm) | Erhverv | 1200 / 1499 / 1000 / 1000 ppm | Min. / Renov. / Std. / Skærpet | 64 (s.61) | "CO2-koncentration i ppm (ved udeniveau på 400 ppm) 1200 14991 1000 1000" (fodnote 1 ved 1499) |
| CO2 over ude | Erhverv | Svarer til +800 / +1099 / +600 / +600 ppm over 400 ppm ude (afledt, ikke angivet som "over ude") | – | 64 | (afledt) |
| Luftmængde pr. person | Erhverv (1,2 met) | ≥ 7,1 / ≥ 5,2 / ≥ 9,4 / ≥ 9,4 L/s pr. person | Min. / Renov. / Std. / Skærpet | 64 | "Luftmængde pr. person i L/s pr person2 ≥ 7,1 ≥ 5,2 ≥ 9,4 ≥ 9,4" |
| Gyldighed | Erhverv | CO2 overholdes i hele brugstiden ved dimensionerende forhold. 1499 ppm (Renovering) ved 100 % belastning | – | 64 | "Krav til CO2-koncentrationen skal overholdes i hele brugstiden ved dimensionerende forhold." / "Skal overholdes ved 100% belastning i rummet." |
| CO2-afgivelse | Voksen, 1,2 met | 20,4 L/h pr. person (17 L/h pr. met) | – | 64, 203 (app. s.108) | "en CO2-produktion pr. person på 17 L/h pr met svarende til 20,4 L/h per person ved 1,2 met" |
| CO2-afgivelse | Børn i børnehave/vuggestue | 12,2 L/h pr. barn | – | 203 | "For børn i børnehaver og vuggestuer kan der regnes med 12,2 L/h per barn." |
| Stationær CO2-formel | Opblanding | c_op = P·20,4·1000/Q_vent [m³/h] + 400 ppm | – | 204 (app. s.109) | "𝑃 ∙ 20,4 L h ∙ 1000 / 𝑄𝑣𝑒𝑛𝑡 + 400 ppm" |
| Særlige arrangementer | Kantine m.m. | Skal holdes ≤ 1499 ppm | – | 64, 205 | "den bør ikke overstige 1499 ppm" |
| CO2 ved dimensionering på < 100 % | Kontor 80 % / mødelokale 70 % | 1150 / 1257 ppm ved fuld belastning | – | 204 | "dimensioneret til 1000 ppm ved en samtidighed på 80% … 1150 ppm" / "70% samtidighed … 1257 ppm" |
| Naturlig/pulsventilation | Erhverv | Gennemsnit i brugstiden ≤ kravet; maks. 1499 ppm | – | 64, 203 | "CO2-koncentrationen ikke overskrider 1499 ppm, heller ikke ved fuld belastning." |
| Undtagelse sommer | Naturlig vent. | > 1499 ppm accepteres når vind ≤ 1 m/s og ude ≥ 22 °C | – | 65 (s.62) | "For timer med både vindhastighed ≤ 1 m/s og udetemperatur ≥ 22°C accepteres det, at CO2-koncentrationen overskrider 1499 ppm." |
| Pulsventilation | Naturlig vent. vinter | Vinduer åbnes 2–3 min hver halve time | – | 176 (app. s.81) | "Ved pulsventilation åbnes vinduerne i 2-3 minutter hver halve time." |
| Designguide naturlig vent. | Erhverv | Egnet: intern last < 15 W/m², nettoareal > 13 m²/person, rumhøjde > 3,2 m, vinterluftskifte < 1 h⁻¹. "Kræver særlige overvejelser": > 30 W/m², < 8 m²/person, < 2,7 m, > 2 h⁻¹ | – | 175 (app. s.80) | "Intern varmebelastning < 15 W/m² 15 - 30 W/m² > 30 W/m²" |
| Rumvolumen pr. person | Erhverv | Egnet > 41,6 m³; mulig 21,6–41,6 m³; < 21,6 m³ kræver særlige overvejelser | – | 176 | "Rumvolumen pr. person > 41,6 m³ 21,6 - 41,6 m³ < 21,6 m³" |
| Manuelle vinduer | Erhverv | Tæller ikke med i termisk eftervisning | – | 60 (s.57) | "manuelt betjente vinduer kan ikke medtages i eftervisningen af termiske indeklima i erhvervsbyggeri." |
| Automatiske vinduer, træk | Erhverv | Åbninger lavere end 2,0 m eller sidehængte vinduer kun når ude > 18 °C | – | 60 | "åbninger placeret lavere end 2,0 m eller sidehængte vinduer kun indgå i den naturlige ventilation, når udeluften er varmere end 18°C" |
| Ventilationsklasser i l/s/m² for erhverv | – | **Ikke angivet.** Kun pr. person / CO2 | – | – | – |
| Samtidighed i anlæg | Distribution | Samtidighed 1 i zoner og distributionskanaler. Kun < 1 i hovedkanaler, hvis det dokumenteres | – | 88–89 (s.85–86) | "Sædvanligvis bør også anvendes en samtidighed på 1 for distributionskanaler" |

---

## 4. Infiltration / lufttæthed

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Infiltration i termisk dok. | Bolig (Sommerkomfort- og BSim-forudsætninger) | **Medregnes ikke (0)** | Alle | 101 (app. s.6) | "Infiltration Infiltration indgår ikke i sommerkomfort og skal derfor ikke medregnes" |
| Infiltration | Erhverv | **Ingen værdi eller regel angivet** | – | – | (nævnes kun kvalitativt, fx "I moderne, tætte bygninger med lav infiltration …", PDF 154) |
| Lufttæthed (q50, n50) | – | **Ikke angivet** nogen steder i dokumentet | – | – | – |

---

## 5. Temperaturkriterier

### 5a. Bolig (Tabel 6), operativ temperatur

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Top sommer (maj–sep) | Bolig | 22,0–28,0 / 22,0–27,0 / 22,0–26,0 °C | Renov. / Std. / Skærpet | 28 (s.25) | "Sommer (maj – september)1 22,0 – 28,0 22,0 – 27,0 22,0 – 26,0" |
| Top overgang (apr, okt) | Bolig | 20,0–28,0 / 21,0–27,0 / 21,0–26,0 °C | Renov. / Std. / Skærpet | 28 | "Overgang (april og oktober)1 20,0 – 28,0 21,0 – 27,0 21,0 – 26,0" |
| Top vinter (nov–mar) | Bolig | 20,0–27,0 / 21,0–26,0 / 21,0–25,0 °C | Renov. / Std. / Skærpet | 28 | "Vinter (november – marts)1 20,0 – 27,0 21,0 – 26,0 21,0 – 25,0" |
| Nedre grænse | Bolig | Dokumenteres ved varmeafgivernes kapacitet, ikke ved simulering | Alle | 28 | "Nedre temperaturgrænse dokumenteres ved varmeafgivernes kapacitet." |
| Overskridelse overgang + sommer | Bolig | ≤ 100 h over øvre grænse; ≤ 25 h over øvre grænse + 1 °C | Alle tre | 28 | "Timer over øvre temperaturgrænse … 100 … Timer over øvre temperaturgrænse + 1°C … 25" |
| Overskridelse vinter | Bolig | Ingen krav (–) for Renov./Std.; ≤ 50 h for Skærpet | Skærpet | 28 | "Toleranceoverskridelser vinter … Timer over øvre temperaturgrænse - - 50" |
| Evalueringstimer | Bolig (BR-dok.) | Alle timer (bolig i brug hele tiden). Ved "reelle" forudsætninger: timer med personer hjemme | – | 101, 131 | "En bolig anses for at være i brug hele tiden" |
| Konsekvens Standard | Bolig | 100 h > 27 °C og 25 h > 28 °C om sommeren (svarer til BR18) | Standard | 28, 38 | Afledt af tabellen. For renovering: "i resultat-filen for Be18 opgøres timer over 26°C, 27°C, 28°C og 29°C." |
| Trækrisiko | Bolig, rum med indblæsning | ≤ 25 / ≤ 20 / ≤ 15 % i 94 % af brugstiden | Renov. / Std. / Skærpet | 28 | "Trækrisiko (draught rate) i 94% af brugstiden ≤ 25% ≤ 20% ≤ 15%" |
| Træksituation | Bolig | Rum 22 °C, indblæsning ved ude −4,8 °C, basisluftmængde | – | 35 (s.32) | "En rumtemperatur på 22°C • Den aktuelle indblæsningstemperatur ved en udetemperatur på -4,8°C" |
| RH | Bolig (kun med mek. vent.) | ≥ 20 / ≥ 20 / ≥ 25 % i ≥ 95 % af brugstiden (vintermåneder); interval 20–70 % | Renov. / Std. / Skærpet | 28, 140 | "Relativ fugtighed i minimum 95% af brugstiden2 ≥ 20% ≥ 20% ≥ 25%" / "Kravet til relativ fugtighed skal dokumenteres i 95% af brugstiden for vintermånederne." |
| Krit. overfladetemp. | Bolig + erhverv | 13,0 °C (fugtbelastningsklasse 2); 16,2 °C (klasse 3) | Alle | 28, 55 | "Fugtbelastningsklasse 2 13,0 … Fugtbelastningsklasse 3 16,2" |
| Køling i bolig | Bolig | Ingen kølesetpunkt angivet. Køling kræver dynamisk simulering | – | 36 (s.33) | "Ved dimensionering af aktiv køling … skal det termiske indeklima i en bolig beregnes ved hjælp af dynamiske simuleringsprogrammer." |
| Varmesetpunkt bolig | – | **Ikke angivet** (kun nedre Top-grænser og "varmeafgivernes kapacitet") | – | 28 | – |

### 5b. Erhverv (Tabel 19 og 20), operativ temperatur i brugstiden

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Top sommer (maj–sep) | Erhverv | 22,0–27,0 / 22,0–27,0 / 22,0–26,0 / 22,5–25,5 °C | Min. / Renov. / Std. / Skærpet | 55 (s.52) | "Sommer (maj – september) 22,0 – 27,0 22,0 – 27,0 22,0 – 26,0 22,5 – 25,5" |
| Top overgang (apr, okt) | Erhverv | 21,0–27,0 / 21,0–27,0 / 21,0–26,0 / 21,0–25,5 °C | Min. / Renov. / Std. / Skærpet | 55 | "Overgang (april og oktober) 21,0 – 27,0 21,0 – 27,0 21,0 – 26,0 21,0 – 25,5" |
| Top vinter (nov–mar) | Erhverv | 21,0–25,0 / 21,0–25,0 / 21,0–24,5 / 21,0–24,0 °C | Min. / Renov. / Std. / Skærpet | 55 | "Vinter (november – marts) 21,0 – 25,0 21,0 – 25,0 21,0 – 24,5 21,0 – 24,0" |
| Gyldighed | Erhverv | 1,0–1,5 met; 0,5 clo sommer / 1,0 clo vinter | – | 55 | "aktivitetsniveau på ca. 1,0 - 1,5 met og ved en påklædning på ca. 0,5 clo om sommeren og 1,0 clo om vinteren" |
| Overskridelse apr–okt | Erhverv | ≤ 100 h (5 dage/uge) / ≤ 140 h (7 dage/uge) over øvre grænse | Alle | 56 (s.53) | "timer med overskridelse af øvre temperaturgrænse Maks 100 Maks 140" |
| Overskridelse apr–okt, +1 °C | Erhverv | ≤ 25 h / ≤ 35 h | Alle | 56 | "øvre temperaturgrænse + 1°C Maks 25 Maks 35" |
| Overskridelse nov–mar | Erhverv | ≤ 50 h / ≤ 70 h | Alle | 56 | "Vinterperiode … Maks 50 Maks 70" |
| Overskridelse nov–mar, +1 °C | Erhverv | ≤ 10 h / ≤ 14 h | Alle | 56 | "Maks 10 Maks 14" |
| Hvilke timer | Erhverv | Kun timer i brugstiden. Antal afhænger af brugsdage, ikke daglængde; 100 h ≈ 5 % af brugstiden apr–okt | – | 56, 167 | "Tabel 20. Tilladelige toleranceoverskridelser for operativ temperatur i brugstiden." / "svarer toleranceoverskridelserne for øvre grænse til ca. 5% af brugstiden." |
| Kort brugstid (≤ 4 h/dag) | Erhverv | 5 % af brugstiden over øvre grænse (apr–okt), øvrige justeres tilsvarende | – | 56, 167 | "Ved brugstid på fire timer eller derunder pr. dag anvendes toleranceoverskridelser svarende til 5% af brugstiden" |
| Kantine | Kantine | Tælles kl. 11–14. 5 % af timerne, heraf maks. 1,25 % > +1 °C. Ved 5-dages uge: 40 h / 10 h | – | 167, 200 | "optælles antallet af varme timer for de tre timer fra kl. 11 til kl. 14 … 40 timer over øvre temperaturgrænse og 10 timer over øvre temperaturgrænse + 1°C" |
| Sommerferie fratrukket | Erhverv, 5 d/uge | −8 h/uge (øvre grænse) og −3 h/uge (+1 °C). Fx 3 uger: 76 h / 16 h | – | 167–168 | "100 timer – 3 uger · 8 timer/uge = 76 timer … 25 timer – 3 uger · 3 timer/uge = 16 timer" |
| Særligt arrangement | Kantine | Anbefalet ≤ 29 °C | – | 200 | "Det anbefales, at temperaturen ikke overskrider 29°C ved denne type arrangementer" |
| Nedre grænse / natkøling | Erhverv | Må underskrides med maks. 1 °C i første time (sommer) ved natkøling | – | 56, 166 | "Det tillades, at den nedre temperatur underskrides den første time med maksimalt 1°C om sommeren for at optimere natkøling." |
| Varmesystem | Erhverv | Dimensioneres til minimumstemperaturen i hele brugstiden. Nedre grænse ≈ "opvarmningssætpunkt" | – | 166, 230 | "Varmesystemet i en bygning dimensioneres til at opretholde de angivne minimumtemperaturer i hele brugstiden." |
| Eksplicit varme-/kølesetpunkt | Erhverv | **Ikke angivet** som tal (kun intervallerne ovenfor) | – | – | – |
| Trækrisiko | Erhverv | ≤ 25 / ≤ 25 / ≤ 20 / ≤ 15 % (Min. og Renov. "lever ikke op til BR") | Min. / Renov. / Std. / Skærpet | 55 | "Trækrisiko / draught rate i %1 ≤ 25 * ≤ 25 * ≤ 20 ≤ 15" |
| Trækoverskridelse | Nybyg / renovering | Nybyg: 6 % år / 8 % måned / 10 % uge (126 / 14 / 4 h ved 40 h/uge). Renovering: 7 / 10 / 12 % | – | 59 (s.56), 177 | "Nybyg Andel af brugstiden 10% 8% 6%" |
| Træk-scenarier | Erhverv, mek. vent. | Sommer varm (øvre grænse; min. indbl.temp; maks. luft), sommer middel, vinter middel | – | 59, 171 | "Sommer varm Øvre grænse Minimum Maksimum" |
| RH | Erhverv | ≥ 20 / ≥ 20 / ≥ 25 % (Renov. / Std. / Skærpet) i 95 % af brugstiden | – | 55 | "Relativ fugtighed i %2 ≥ 20 ≥ 20 ≥ 25 … 2) Skal overholdes 95% af brugstiden." |
| Temperaturvariation over døgnet | Erhverv | Bør evalueres, især i overgangsperioden. Kvalitativt, ingen grænse | – | 56 | "bør temperaturvariationer i løbet af en dag evalueres" |

---

## 6. Regler for opsætning af termisk simulering

| Parameter | Rumtype | Værdi | Kategori/klasse | Side | Citat |
|---|---|---|---|---|---|
| Vejrdata | Erhverv | Nyeste DRY-fil, simulér for det angivne kalenderår, 8760 timer på timebasis | – | 57 (s.54) | "Analyserne udføres på timebasis for alle 8760 timer i vejrdataåret. I henhold til bygningsreglementet benyttes nyeste DRY vejrdata-fil, og der simuleres for det angivne kalenderår." |
| Vejrdata | Bolig | Nyeste gældende DRY-år. Træk- og fugtgrundlag nævner eksplicit DRY 2013 | – | 102, 137 | "Beregningerne for termisk komfort i boliger udføres jf. BR18 på grundlag af det nyeste gældende DRY-år." |
| Resultatvariabel | Erhverv/BSim | Timemiddel af operativ temperatur = BSim "TopMean" | – | 169 (app. s.74) | "Ved evaluering af det termiske indeklima benyttes middelværdien for den operative temperatur for hver time. I BSim hedder denne "TopMean"." |
| Zoneopdeling | Storrumskontor | Opdel rum med varierende last/orientering i flere zoner (fx øst/vest) | – | 170 | "så fx den østvendte og vestvendte del af et storrumskontor ikke simuleres sammen." |
| Rumvalg | Erhverv | Kritiske + repræsentative rum. Alle rum med fast ophold skal være repræsenteret. Gerne typiske rumtyper × 4 orienteringer | – | 57, 87 (s.84) | "Som minimum foretages analyse for kritiske rum. Alle rum med fast ophold bør være repræsenteret eller dækket af de udførte simuleringer." |
| Rumvalg | Bolig | Kritisk rum (typisk mod S/SV/SØ). Mindste udluftningsmængde af kritisk rum og hele boligen | – | 31 (s.28), 106 | "rum beliggende imod S, SV, SØ – de kritiske rum" |
| Termisk masse | Bolig | Rumspecifik, ikke bygningens samlede | – | 29 (s.26) | "Den termiske masse skal tilpasses det individuelle rum" |
| Skygger | Bolig + erhverv | Kun eksisterende og igangsatte bygninger. Ikke fremtidige lokalplaner og ikke enkeltstående træer/buske | – | 30 (s.27), 57 | "Skygger fra enkeltstående træer og buske medtages ikke i beregningerne." |
| Skyggeeffekt | Bolig | Uendeligt udhæng vs. reelt: 154 h vs. 241 h > 27 °C (BSim-eksempel) | – | 107 (app. s.12) | "Resultatet: 154 timer > 27°C Resultatet: 241 timer > 27°C" |
| Udluftnings-setpunkt (BR-dok.) | Bolig | ½ luftmængde ved Top > 23,5 °C, fuld ved 24,5 °C, hele året | – | 101 (app. s.6) | "Naturlig ventilation aktiveres med halv luftmængde ved en operativ temperatur over 23,5°C og med fuld luftmængde ved 24,5°C hele året" |
| **Udluftnings-setpunkt i BSim** | Bolig | **24 °C med faktor 0,5; 25 °C med faktor 1** | – | 103 (app. s.8) | "Derfor anbefales at sætte setpunktet til 24°C med faktor 0,5 (halvt luftskifte) og 25°C med faktor 1 (fuldt luftskifte) når BSim benyttes." |
| Udluftnings-tidsplan | Bolig | Dag-luftmængde kl. 08–24, nat-luftmængde kl. 00–08, alle måneder | – | 101 | "Kl. 08.00-24.00 anvendes luftmængden Sommer, dag … Kl. 00.00-08.00 anvendes luftmængden nat" |
| Udluftning, dag (formel) | Bolig, manuelle vinduer | Tvær: (Aeff/gulvareal [%] / 1,5 %) × 1,8 L/s/m². Ensidet: (Aeff/gulvareal [%] / 4,0 %) × 0,9 L/s/m² | – | 31, 115 (app. s.20) | "𝑞𝑛,𝑠𝑡𝑣æ𝑟 = (𝐴𝑒𝑓𝑓 [𝑚2] / 𝑏𝑟𝑢𝑡𝑡𝑜 𝑔𝑢𝑙𝑣𝑎𝑟𝑒𝑎𝑙 [%] / 1,5%) × 1,8 L/s pr. m²" (formlen er hakket i udtrækket) |
| Udluftning, referenceværdier | Bolig | Manuelt dag: tvær 1,8 / ensidet 0,9 L/s/m² (Aeff ≥ 1,5 % / ≥ 4 %). Automatisk dag: 1,8 / 1,8. Nat: tvær 1,2 (Aeff ≥ 1 %) / ensidet 0,6 (Aeff ≥ 2 %) | – | 115 | "Udluftning om natten 1,2 L/s pr. m2 0,6 L/s pr. m2 Tvær: ≥ 1,0% af etagearealet Ensidet: ≥ 2% af etagearealet" |
| **Øvre grænse udluftning** | Bolig | Dag ≤ 6 L/s/m²; nat tvær ≤ 1,2; nat ensidet ≤ 0,6 L/s/m² | – | 32 (s.29), 115 | "Dag 6 L/s pr. m2 … Nat – tvær 1,2 L/s pr. m2 … Nat – ensidet 0,6 L/s pr. m2" |
| Eksempel A1 | Lejlighed | Dag: 2,5 L/s/m² ved 23,5–24,5 °C, 5,0 ved ≥ 24,5 °C. Nat: 0,6 / 1,2 L/s/m² | – | 103 | "Top ≥ 23,5°C og < 24,5°C = 2,5 L/s pr. m2 … Top ≥ 24,5°C = 5,0 L/s pr. m2" |
| Støjbelastet facade | Bolig | Kl. 07–19 fuldt åbningsareal; kl. 19–07 maks. 0,35 m² pr. ventilationsvindue | – | 33 (s.30), 128 | "Kl. 19-07 Maksimalt 0,35 m2 for alle ventilationsvinduer" |
| Begrænsninger | Bolig | Hoveddør tæller ikke; døre i stueplan ikke åbne om natten uden lås; højt sidehængt vindue (≥ 1,5 m): areal/3 | – | 33 | "Hoveddøren kan ikke anvendes som åbningsareal til naturlig ventilation" |
| Udluftning, reelle forudsætninger | Bolig | Fuld luftmængde ved Top = 24 °C | – | 131 | "Naturlig ventilation aktiveres med fuld luftmængde ved Top = 24°C" |
| Solafskærmning (BR-dok.) | Bolig | Aktiveres ved direkte sol ≈ 150 W/m² | – | 101 | "Solafskærmningen aktiveres ved direkte solindstråling, som nogenlunde kan omskrives til 150 W/m2" |
| Solafskærmning (reelle forudsætninger) | Bolig | 60.000 lux på facaden eller 500 W/m² direkte sol udvendigt | – | 131 | "60.000 lux på facaden. - Direkte solindstråling udvendigt på facaden på 500 W/m2." |
| Solafskærmning + udluftning | Bolig | Kun på vinduer, der ikke bruges til udluftning (undtagen fx markiser). Indvendigt gardin Fc = 0,8 (klar 3-lagsrude) | – | 34 (s.31), 127 | "Fc = 0,8 for gardin bagved med en almindelig klar 3-lagsrude." |
| Dynamisk sim. anbefalet | Bolig | Når Fc < 0,8; ved køling, støjbelastning eller dynamiske facader | – | 29, 34 | "dynamiske simuleringsprogrammer anvendes ved solafskærmninger, som har en afskærmningsfaktor lavere end 0,8." |
| Mek. vent. i bolig | Bolig | Kl. 0–24 hele året med basisluftmængde (fx 0,38 L/s/m²) | – | 103 | "Mekanisk ventilation Aktiv hele året kl. 0.00-24.00 med 0,38 L/s pr. m2" |
| Solafskærmningstid | Erhverv | Vægtet tid ≤ 25 / ≤ 25 / ≤ 20 / ≤ 15 % af brugstiden kl. 7–18; ≤ 30 / 30 / 25 / 20 % ved felter ≤ 5 m + manuel overstyring | Min. / Renov. / Std. / Skærpet | 67 (s.64), 58 | "Vægtet solafskærmningstid i forhold til brugstid i % 3 ≤ 25 ≤ 25 ≤ 20 ≤ 15" |
| Solafskærmning i sim. | Erhverv | Tæller i afskærmningstiden, hvis den bruges termisk. Uden for brugstid ubegrænset | – | 57–58 | "Udenfor brugstid kan solafskærmning benyttes uden begrænsninger." |
| Styring | Erhverv | Fx aktivering ved 20 %-fraktilen af solindfald kl. 7–18; tilbage til automatik 1 h efter manuel overstyring. Lavere setpunkt i marts kan være nødvendigt | – | 192, 189, 58 | "det anbefales, at solafskærmningen går tilbage til automatisk drift 1 time efter der har været manuel overstyring" |
| Solafskærmende glas | Erhverv | Tæller som solafskærmning hele tiden (vægtfaktor fx 0,15–0,60) | – | 183, 193 | "Solafskærmende glas er en form for solafskærmning." |
| Natkøling | Erhverv | Kvalitativt: størst effekt i tungt byggeri; ikke passiv ved mekanisk ventilation | – | 56 | "… har størst effekt i tungt byggeri og ringe effekt i let byggeri" |
| Robusthed | Bolig | Udluftning dag −30 %; nat 0 eller 100 %; vejrdata DRY 2050 eller HOT_2001-2019 | Skærpet: krav; ellers anbefales | 37 (s.34) | "qn,s, dag (L/s m²) ÷ 30% … qn,s, nat (L/s m²) 0 eller 100% … DRY-år 2050 eller HOT_2001-2019" |
| Robusthed | Erhverv | 3 ekstra kørsler: intensiv brug, TMY2050, begge. Rapportér timer > 25/26/27/28 °C | Skærpet: krav | 62 (s.59), 179–180 | "antal timer over 25°C, 26°C, 27°C og 28°C" |
| Fugtsimulering | Bolig/erhverv | Stabilisér ≥ 3 år og brug sidste år | – | 141 | "Stabilisering opnås typisk ved at køre simuleringerne i mindst tre år og anvende data fra det sidste år" |
| Analyseuger (kantinearrangement) | Kantine | Uge 32 (varm sommer), 25, 15/43, 6 | – | 201 (app. s.106) | "Varm sommeruge, fx uge 32 … Almindelig vinteruge, fx uge 6" |

---

## 7. Dagslys (kort)

Bolig: korrigeret glas/gulv ≥ 10 % eller ≥ 300 lux; Skærpet kun ≥ 300 lux (PDF 44, s.41). Erhverv: ≥ 8 % (Min.) / ≥ 10 % eller ≥ 300 lux (Std./Skærpet), "På 50% af det relevante gulvareal i halvdelen af dagslystimerne". Krav gælder ikke møderum. Elektrisk belysning ≥ 500 lux på arbejdsfeltet (PDF 67, s.64). Der er **ingen dagslysfaktor (DF)-krav**.

---

## 8. Hvad der IKKE står i vejledningen (vigtigt for tjekkeren)

- Ingen eksplicitte **varme- eller kølesetpunkter** (kun Top-intervaller pr. periode og klasse).
- Ingen **infiltrations- eller lufttæthedsværdi** for erhverv. For bolig (BR-dok.): infiltration = 0.
- Ingen ventilationskrav i **L/s/m² for erhverv** og ingen luftskifte (h⁻¹)-krav, bortset fra designguidens vinterluftskifte for naturlig ventilation.
- **Skoler/klasserum**: kun henvisning til skolevejledningen (2021). **Daginstitution**: kun 60 W/barn og 12,2 L/h CO2/barn. Øvrige krav som erhverv.
- Timeværdierne i **brugsprofilerne** (app. A.7 og G.3) findes kun som diagrammer og er ikke med i tekstudtrækket. De skal aflæses i PDF'en.

## 9. Mapping til DS/EN 16798-1-kategorier (app. J)

- Bolig Top: Renovering = nedre II / øvre IV; Standard = nedre I / øvre III; Skærpet = nedre I / øvre II (PDF 227).
- Erhverv øvre grænse (sommer+overgang / vinter): Min. III / III; Renov. III / III; Std. II / II-III; Skærpet I / II.
- Erhverv nedre grænse (sommer / vinter+overgang): Min., Renov., Std.: III / I; Skærpet: II-III / I. Den nedre vintergrænse betegnes "Opvarmningssætpunkt i langt de fleste bygninger" (PDF 230).
- Bolig L/s pr. person: Standard ≈ 16798-1 III, Skærpet 16798-1 II (PDF 228).
