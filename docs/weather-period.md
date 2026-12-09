# Vejrfil og simuleringsperiode

Status: v0.3 fase 4 (2026-12-09). Kilde: BSim's kildekode (kun læst) og kørsler med BSimCLI
8.26.12.1.

## Vejrfilens format (`.dry`/`.try`)

BSim's eget binære format (`DISMDL/SIT2.h`, `SIT2.cpp:316-420`, standard MSVC-pakning):

| Format | Header | Dagspost |
|---|---|---|
| `@DXY` (nyest, med vind i m/s og lufttryk) | `"@DXY" + NUL`, `id[32]`, pad, double breddegrad, længdegrad, tidszone, højde fra byte 40 (i alt 72 B) | 386 B |
| `@DRY` | som `@DXY` | 290 B |
| gammelt (intet stempel) | `id[16]`, double breddegrad, stedtidstillæg (32 B). Længdegrad = stedt/4 + 15, tidszone 1, højde 0 | 242 B |

En dagspost starter med `måned*32 + dag` (short) og har derefter 24 timer.

Verificeret på installationens fem filer (`list_weather_files`), som alle giver præcis 365 poster:

| Fil | Format | Station | Bredde | Længde | Højde |
|---|---|---|---|---|---|
| CPH.DRY | gammelt | København DRY | 55,4 | 12,19 | 0 |
| Danmark.dry | @DRY | Denmark dry | 55,4 | 12,19 | 0 |
| Danmark-v2.dry | @DXY | Denmark dry | 55,4 | 12,19 | 0 |
| Danmark_2013.dry | @DXY | nDRY 2013 | 55,793 | 12,16 | 10 |
| Danmark_DRY2025_2026-12-01.dry | @DXY | SJAELSMARK, -, DNK | 55,876 | 12,412 | 40 |

- `.epw` importeres kun i BSim's GUI (`DISVIEW/Weather.cpp`). BSimCLI læser `.dry`/`.try`.
- **Søgning:** først stien i `SITE/weather_file`, derefter `<BSimCLI-mappe>\Climate\<filnavn>`
  (`BSimCLI/ModelRunner.cpp:53-90`). `set_weather` gemmer den fulde sti.

## Placering (LOCATION) og solen

- Har modellen et LOCATION-objekt, bruger simuleringen det (`TSBI5/SIMBUILD.CPP:507-520`).
  Vejrfilens header bruges kun, hvis LOCATION mangler.
- Når man vælger en vejrfil i BSim's GUI, overskrives LOCATION (id, bredde, længde, tidszone,
  højde) med headerens værdier (`DISMDL/SITEDLG.CPP:887-899`). `set_weather` gør det samme
  (`update_location=True`).
- **Fund:** `examples/Testroom_8.26.12.1.bsimxml` bruger DRY2025 (Sjælsmark 55,876/12,412), men
  dens LOCATION er "Denmark dry" (55,4/12,19). `check_model` melder nu den slags ("placering").
- **Verificeret med BSimCLI** (Testroom, året):

  | Variant | ExtTmp middel | qSunRad ThermalZone183 |
  |---|---|---|
  | Original (DRY2025, gammel placering) | 9,592 °C | 1255,5 kWh |
  | Danmark_2013 + placering fra filen | 8,205 °C | 1262,2 kWh |
  | Danmark_2013, gammel placering | 8,205 °C | 1259,1 kWh |

  Vejrfilen bruges, og solindstrålingen følger LOCATION.

## Periode

- `DIS_PROJECT/start_time` og `end_time` skrives som `ÅÅÅÅ.M.D` uden foranstillede nuller
  (`ModelRunner.cpp:256-272`).
- **Kun ét kalenderår:** BSim kan køre ind i næste år (`nYears`), men hvert ekstra år logges i
  sin egen fil (`<model>#12.g97`), og BSimCLI skriver `--results` ud fra det første års log
  (`ModelRunner::SaveResult`). Det er verificeret: 2011.10.1–2012.4.30 gav resultater til
  2011-12-31 h24 (2208 timer) og en `#12.g97`. `set_period` afviser derfor perioder over nytår.
  Det kunne være et BSim-issue.
- Ugedage og BSim-uger følger årstallet, så et nyt år flytter skemaerne til andre datoer.
  `set_period` siger til, når året skifter.
- Verificeret: 2011-06-01–2011-08-31 giver 2208 timer fra 06-01 h1 til 08-31 h24.
