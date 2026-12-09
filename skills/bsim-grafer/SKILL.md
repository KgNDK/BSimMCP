---
name: bsim-grafer
description: Lav grafer af BSim-simuleringsresultater (bsim-plugin) – månedsforbrug, varighedskurver for temperatur, typiske døgn, perioder med overtemperatur og sammenligning af varianter. Brug når brugeren beder om en graf, figur, plot, kurve eller visualisering af BSim-resultater, eller når et tidsforløb forklarer resultatet bedre end en tabel.
---

# Grafer af BSim-resultater

Hent data med `results_series` (kompakte serier) og aldrig ved at læse resultatfilen ind i
samtalen. Én graf besvarer ét spørgsmål. Skriv spørgsmålet som grafens titel.

## Vælg graf efter spørgsmålet

| Spørgsmål | `results_series` | Graf |
|---|---|---|
| Hvor meget energi pr. måned? | `variable="qHeating", aggregate="month"` | Søjler pr. måned. Ved flere zoner bruges grupperede søjler, eller stablede, hvis summen er pointen |
| Hvor tit bliver det for varmt? | `variable="Top", aggregate="duration"` | Varighedskurve: timer på x og °C på y med vandrette linjer ved 26 og 27 °C |
| Hvordan ser en varm dag ud? | `variable="Top", aggregate="profile", month=7` | Linje over døgnets timer 1–24. Tilføj gerne `ExtTmp` som grå linje |
| Hvad sker der i en bestemt uge? | `aggregate="hours", start="2011-07-10", end="2011-07-16"` | Linje over timer (højst to uger) |
| Hvordan varierer det over året? | `variable="Top", aggregate="day"` | Linje for dagsmiddel, evt. med et bånd mellem min og maks |
| Hvor kommer varmen fra? | `aggregate="month"` for qHeating, qSunRad, qPeople, qEquipment, qLighting og qTransmis | Stablede søjler pr. måned (tilskud op, tab ned) |
| Er variant B bedre end A? | Samme kald på begge `run_dir` | Samme graftype med to serier, A og B, i samme akser |

Mangler en variabel i resultaterne, så kør igen med `run_simulation(path, variables=[...])`.
Den varmeste uge finder du med `aggregate="day"` (største `max`), og derefter
`aggregate="hours"` omkring den.

## Udseende

- **Danske tekster:** Akser med størrelse og enhed, fx "Operativ temperatur (°C)" og
  "Varme (kWh)". Måneder skrives jan, feb, mar osv. Brug decimalkomma i etiketter.
- **Faste farver pr. zone** i alle grafer i samme samtale. Ude (`[Outdoor]`) er altid grå og
  stiplet. Kravgrænser (26 og 27 °C) er tynde vandrette linjer med etiket.
- Højst ca. 6 serier pr. graf. Har modellen flere zoner, så vis de mest interessante (fx flest
  timer over 26 °C) og nævn de øvrige.
- Søjler starter i 0. Temperaturakser behøver ikke at starte i 0.
- Ingen 3D, ingen dobbelte y-akser og ingen lagkagediagrammer for tidsforløb.
- Skriv under grafen 1–2 sætninger om, hvad man skal se ("ThermalZone183 er over 27 °C i
  140 timer, næsten kun i juli og august").

## Sådan tegnes grafen

Brug den første mulighed, der findes i miljøet:

1. **Et visnings- eller artifact-værktøj** (fx en dataviz-skill eller en HTML-side, Claude kan
   vise). Lav en selvstændig side med grafen eller grafer og dataene indlejret.
2. **En lokal HTML-fil:** Skriv `<run_dir>/graf_<emne>.html` med inline SVG eller en lille
   JavaScript-graf uden eksterne afhængigheder, og giv brugeren stien.
3. **Python med matplotlib**, hvis det er installeret: Brug `export_results` til at få en CSV,
   plot fra den, gem en PNG i kørselsmappen, og giv stien.

Kopiér tallene fra `results_series` direkte ind i grafen. Ret ikke i dem, og glat dem ikke.
Skriv kørselsmappen og perioden i en lille fodnote, så grafen kan genskabes.

## Rapport

Beder brugeren om "en rapport" eller "et overblik", så saml på én side:
1. Konklusionen.
2. Tabellerne fra skill `bsim-resultater`.
3. Varighedskurve for Top.
4. Månedssøjler for energi.
5. Et typisk døgn i den varmeste måned.

Brug samme farver gennem hele rapporten.
