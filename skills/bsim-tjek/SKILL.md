---
name: bsim-tjek
description: Tjek en BSim-model (bsim-plugin) mod branchevejledningerne for indeklima (nybyggeri/renovering og skoler) for at finde åbenlyse modelfejl – personer, varme pr. person, udstyr, belysning, ventilation, infiltration, sætpunkter, brugstid, skemaer der aldrig kører, brudte referencer, vejrfil og periode – og vurdér overtemperatur og CO₂ efter en kørsel. Brug når brugeren beder om at tjekke, validere, kvalitetssikre eller "se om der er fejl i" en model, eller spørger om den overholder branchevejledningen.
---

# Tjek af BSim-model mod branchevejledningerne

Grundlag:
- *Branchevejledning for indeklima – nybyggeri og renovering* (bolig og erhverv).
- *Branchevejledning for indeklima i skoler* (klasselokaler og grupperum).

Tallene står med side og citat i `docs/reference/` i plugin-repoet. Felternes betydning i BSim står i `docs/bsim-systems.md`.

## Arbejdsgang

0. **Få den fulde sti:** Er stien forkortet (fx `C:\...\model.bsimxml`) eller kun et filnavn, så spørg
   efter den fulde sti. Søg ikke på disken: der kan ligge flere kopier af samme model.
1. **Find zonerne:** `list_zones(path)`. Modellen ved ikke, hvad en zone bruges til.
2. **Spørg om rumtypen for hver zone**, medmindre brugeren allerede har sagt det. Mulige typer:
   - `klasselokale`, `grupperum` (skolevejledningen)
   - `kontor` (1–2 personer), `storrumskontor`, `mødelokale`, `daginstitution` (erhverv)
   - `bolig` (BR-dokumentation)

   Spørg også om klassen, hvis den ikke er Standard:
   - Erhverv: minimum, renovering, standard eller skaerpet.
   - Skole: minimum, br18, standard eller standard+.
   - Bolig: renovering, standard eller skaerpet.

   Gæt ikke rumtypen ud fra zonens navn uden at få det bekræftet.
3. **Tjek indstillingerne:** `check_model(path, room_types={...}, klasse=...)`.
4. **Præsentér fundene** (se nedenfor) og foreslå rettelser. Ret aldrig i inputmodellen. Ændringer
   laves i en kopi med skriveværktøjerne (fase 6).
5. **Simulér:** `run_simulation(path)`. Standardlisten logger TopMean og Co2, som vejledningerne
   vurderer på. Har modellen en egen resultatliste, så tilføj `variables=["TopMean", "Co2"]`.
6. **Vurdér resultaterne:** `check_results(run_dir, room_types, klasse)`. Spørg om sommerferie. For
   skoler bruges ofte 6 uger, fx `sommerferie_uger=[26, 27, 28, 29, 30, 31]`. Vis i så fald også
   resultatet med hele sommeren, som vejledningerne anbefaler.

## Præsentation

Start med en linje: "X fejl og Y advarsler i N zoner". Lav derefter én tabel pr. zone med
**fejl først**:

| Status | Tjek | Fund | Ret i BSim | Kilde |
|---|---|---|---|---|
| **Fejl** | ventilation | has_input_fan peger på en varmegenvinder, ikke en ventilator | VENTILATION/has_input_fan | – |
| Advarsel | personer | 0,1 personer på 60 m²; vejledningen regner med ca. 30 | PEOPLE_LOAD/number_of_people | Skolevejl. s. 39 |

- `ok` viser, hvilke tjek der bestod. Nævn dem i én linje, ikke i tabellen.
- Mangler zonen et system (personer, udstyr, lys, varme, ventilation …) eller en persontype
  (`people_type = $`), kan pluginet selv rette det med `add_system` (skill `bsim-modelling`).
  Skriv ikke, at det skal oprettes i BSim.
- Vis `nøgletal` for zonen i en lille tabel: personer, brugstid, W/m², l/s pr. person og
  sætpunkter. Det gør fundene lette at forstå.
- Opsætningsfund (vejrfil, periode) skal stå separat før zonerne.

For `check_results` skal hver zone have:
- timer over grænsen og over grænsen + 1 °C pr. periode med det tilladte antal (`tilladt`)
- CO₂-status
- `varme`, hvis den findes: rummet holder ikke varmesætpunktet. Vis fundet som en advarsel med
  feltet i `ret`. Står der, at varmen giver alt, hvad den kan, er anlægget for lille. Det forklarer
  typisk lave minimumstemperaturer.

Har en periode status `ikke vurderet` (zonen har ingen personer), så skriv **ikke** de tilladte
timer (fx "højst 100") i tabellen. Vis antallet af timer over grænsen, og skriv, at det tæller hele
døgnet og ikke kan sammenlignes med vejledningens krav, før der er personer i zonen.

En overskridelse er en **fejl i forhold til vejledningen**, ikke nødvendigvis en modelfejl. Sig det tydeligt.

## Forbehold, der skal nævnes, når de er relevante

- **BSim's felter er absolutte pr. zone:** `number_of_people` er et antal personer, og
  `task`/`general`/`heat_load` er kW for hele zonen. Den hyppigste fejl er at skrive pr.-m²-værdier
  i disse felter.
- **Brugstid** = timer med personer i zonen (fra personsystemets skema). Uden personer kan
  brugstiden ikke vurderes, og alle timer tælles.
- **Placering:** Fundet "placering" betyder, at modellens LOCATION ikke passer med vejrfilen, så
  solen regnes for et andet sted. Ret det med `set_weather(path, <samme vejrfil>)`.
- **Skemaer:** `describe_schedules(path)` viser, hvornår hvert system kører. Brug det til at forklare
  fund om brugstid og skemaer, og se efter noten "weeks 1-53 make it active all year" (fx
  sommervarme fra en "vinter"-definition).
- **CO₂ ude:** Grænserne er angivet ved 400 ppm ude. Modeller lavet i BSim 7.16 har 350 ppm i
  `SITE/co2`. Det er rettet fra 7.23, men værdien følger med, når en gammel model gemmes i en ny
  version. Tjekket advarer, og grænsen anvendes som overskud over modellens eget udeniveau.
- **Ikke dækket af vejledningerne:** faglokaler, idræt, musik og SFO (skole) samt infiltration og
  lufttæthed (erhverv). Sig det, i stedet for at finde på et krav.
- **Robusthed** (DRY 2050, intensiv brug) og **dagslys** kontrolleres ikke af værktøjet.
