"""Result variables BSim can log, and turning short names into PARAMS entries.

Source: the StatParm tables in TSBI5/TS97STAT.CPP (BSim 8.26.12.1), checked against the
variable catalogue in a .g97 log and a real BSimCLI run. Details in docs/result-variables.md.

BSimCLI drops a PARAMS entry silently unless name, object and unit are spelled exactly as here
(case included), so entries are always built from this table, never typed freely.
"""

from __future__ import annotations

import difflib
import re

from bsim_mcp.adapter.model import field_text

OUTDOOR = "[Outdoor]"  # the weather object's id in the results; "Outdoor" is dropped silently

# group -> (model object type whose <id> is the result object, {variable: (unit, description)})
GROUPS: dict[str, tuple[str | None, dict[str, tuple[str, str]]]] = {
    "outdoor": (None, {
        "ExtTmp": ("°C", "Udelufttemperatur (tør)"),
        "HumRatio": ("kg/kg", "Fugtindhold i udeluften"),
        "NormRad": ("kW/m²", "Direkte solstråling, vinkelret"),
        "DifRad": ("kW/m²", "Diffus solstråling på vandret"),
        "CldCover": ("-", "Skydække, ottendedele"),
        "WindSpeed": ("m/s", "Vindhastighed"),
        "SunAz": ("deg", "Solens azimut fra nord"),
        "SunH": ("deg", "Solhøjde"),
        "SkyTmp": ("°C", "Himmeltemperatur"),
        "RelHumid": ("%", "Relativ fugtighed ude"),
        "WindDir": ("deg", "Vindretning fra nord"),
        "AtmPres": ("Pa", "Lufttryk"),
    }),
    "zone": ("THERMAL_ZONE", {
        "Top": ("°C", "Operativ temperatur ved timens slutning"),
        "TopMean": ("°C", "Operativ temperatur, middel over timen"),
        "Ti": ("°C", "Indelufttemperatur"),
        "TiMean": ("°C", "Indelufttemperatur, middel over timen"),
        "Tmrt": ("°C", "Middelstrålingstemperatur"),
        "TzFloor": ("°C", "Lufttemperatur ved gulv (Kappa)"),
        "TzInlet": ("°C", "Indblæsningstemperatur (Kappa)"),
        "TzReturn": ("°C", "Udsugningstemperatur ved loft (Kappa)"),
        "AirChange": ("/h", "Luftskifte"),
        "Co2": ("ppm", "CO2-indhold"),
        "PAQ": ("-", "Oplevet luftkvalitet"),
        "HumRatio": ("kg/kg", "Fugtindhold i indeluften"),
        "RelHumid": ("%", "Relativ fugtighed inde"),
        "GrossSun": ("kW", "Solindfald gennem alle vinduer"),
        "AdjacSun": ("kW", "Sol til/fra naborum gennem vinduer"),
        "DayIllum": ("lux", "Dagslys i referencepunkt"),
        "DayIllum2": ("lux", "Dagslys i sekundært referencepunkt"),
        "TotIllum": ("lux", "Dagslys + kunstlys i referencepunkt"),
        "ElecLight": ("lux", "Kunstlys i referencepunkt"),
        "qHeating": ("kW", "Opvarmning"),
        "qCooling": ("kW", "Køling (negativ)"),
        "qInfilt": ("kW", "Infiltration"),
        "qVenting": ("kW", "Udluftning"),
        "qSunRad": ("kW", "Sol gennem vinduer (netto)"),
        "qPeople": ("kW", "Personer"),
        "qEquipment": ("kW", "Udstyr"),
        "qLighting": ("kW", "Belysning"),
        "qTransmis": ("kW", "Transmission"),
        "qMixing": ("kW", "Luftudveksling med naborum"),
        "qVentilat": ("kW", "Ventilationsanlæg"),
        "qHeatPump": ("kW", "Varmepumpe, tilført"),
        "qHeatPumpEl": ("kW", "Varmepumpe, el"),
        "Infilt": ("m³/s", "Infiltration ind"),
        "Exfilt": ("m³/s", "Eksfiltration ud"),
        "MixIn": ("m³/s", "Mixing ind fra naborum"),
        "MixOut": ("m³/s", "Mixing ud til naborum"),
        "VentIn": ("m³/s", "Udluftning ind"),
        "VentOut": ("m³/s", "Udluftning ud"),
        "VentilIn": ("m³/s", "Lokal ventilation ind"),
        "VentilOut": ("m³/s", "Lokal ventilation ud"),
        "VentFrac": ("-", "Andel af åbningsareal i brug (NatVent)"),
        "VentPi": ("Pa", "Middeltryk i zonen (NatVent)"),
        "xPeople": ("kg/h", "Fugt fra personer"),
        "xLoad": ("kg/h", "Fugt fra udstyr/processer"),
        "xMixing": ("kg/h", "Fugt fra naborum"),
        "xVentilat": ("kg/h", "Fugt fra ventilation"),
        "xVenting": ("kg/h", "Fugt fra udluftning"),
        "xInfilt": ("kg/h", "Fugt fra infiltration"),
        "FanPow": ("kW", "Ventilatoreffekt"),
        "HtRec": ("kW", "Varmegenvinding"),
        "ClRec": ("kW", "Kølegenvinding"),
        "HtCoil": ("kW", "Varmeflade"),
        "ClCoil": ("kW", "Køleflade"),
        "Humidif": ("kW", "Befugter"),
        "HumRec": ("kg/h", "Fugtgenvinding"),
        "NvWaterTemp": ("°C", "Vandtemperatur NvCoolCtrl"),
        "InletTmp": ("°C", "Indblæsningstemperatur"),
        "InletHum": ("kg/kg", "Fugt i indblæsningsluft"),
        "ExtractTmp": ("°C", "Udsugningstemperatur"),
        "ExtractHum": ("kg/kg", "Fugt i udsugningsluft"),
        "InVol": ("m³/s", "Indblæsningsluftmængde"),
        "InVolMean": ("m³/s", "Indblæsningsluftmængde, middel"),
        "ExVol": ("m³/s", "Udsugningsluftmængde"),
        "ExVolMean": ("m³/s", "Udsugningsluftmængde, middel"),
        "RtnFrac": ("-", "Recirkuleret andel"),
        **{f"qPow{i}": ("kW", f"Energiforbrug i tarifklasse {i}") for i in range(8)},
        "qSunIn": ("kW", "Sol ind gennem vinduer og åbninger"),
        "qSunSurf": ("kW", "Sol absorberet i zonens flader"),
        "qSunGlass": ("kW", "Sol absorberet i glas"),
        "qSunLost": ("kW", "Sol tabt ud gennem vinduer"),
        "qSunToAir": ("kW", "Sol direkte til luften"),
        "qSunExt": ("kW", "Sol gennem ydervinduer"),
        "qSunGlassOut": ("kW", "Glas-sol afgivet til glassets anden side"),
        "qSunGlassAdj": ("kW", "Sol fra indvendigt glas i naborum"),
        "qHeatBal": ("kW", "Varmebalance (bør være 0)"),
        "qConvGap": ("kW", "Konvektionsforskel flader/zone (diagnose)"),
    }),
    "construction": ("CONSTRUCTION", {
        "SurfTmp1": ("°C", "Overfladetemperatur side 1 (mod zonen)"),
        "SurfTmp2": ("°C", "Overfladetemperatur side 2"),
        "DirRad": ("W/m²", "Direkte sol på yderside"),
        "SkyRad": ("W/m²", "Diffus sol på yderside"),
        "GroundRad": ("W/m²", "Reflekteret sol fra terræn"),
        "qRad1": ("W/m²", "Strålingsbidrag side 1"),
        "qRad2": ("W/m²", "Strålingsbidrag side 2"),
        "qCon1": ("W/m²", "Konvektivt bidrag side 1"),
        "qCon2": ("W/m²", "Konvektivt bidrag side 2"),
        "SurfMoist1": ("kg/kg", "Fugtindhold ved side 1"),
        "SurfMoist2": ("kg/kg", "Fugtindhold ved side 2"),
        "qHeatCool": ("kW", "Gulvvarme/-køling i konstruktionen"),
        "SensorTmp": ("°C", "Sensortemperatur, gulvvarme"),
        "RSurf1": ("m² K/W", "Overgangsmodstand side 1"),
        "RSurf2": ("m² K/W", "Overgangsmodstand side 2"),
        "CondRisk1": ("-", "Kondensrisiko side 1"),
        "CondRisk2": ("-", "Kondensrisiko side 2"),
        "NyDuct": ("m/s", "Luftskifte i yderste luftlag"),
        "Filtration": ("m³/h", "Luft gennem utætheder"),
        "WaterTempMean": ("°C", "Middel-vandtemperatur, gulvvarme"),
        "WaterTempSupply": ("°C", "Fremløbstemperatur, gulvvarme"),
        "WaterMassFlowSupply": ("kg/s", "Vandflow, gulvvarme"),
        "qFaceBal": ("kW", "Konstruktionens energibalance"),
        "qSunAbs1": ("kW", "Sol absorberet side 1"),
        "qSunAbs2": ("kW", "Sol absorberet side 2"),
    }),
    "windoor": ("WINDOOR", {
        "SurfTmp1": ("°C", "Overfladetemperatur mod zonen"),
        "SurfTmp2": ("°C", "Overfladetemperatur bort fra zonen"),
        "GrossSun": ("kW", "Sol på ydersiden af glasset"),
        "NetSun": ("kW", "Sol transmitteret gennem glasset"),
        "SolarShd": ("-", "Solafskærmningsfaktor (1 = fuld skygge)"),
        "Shutter": ("-", "Skodde (1 = lukket)"),
        "ShadFrac": ("-", "Andel skygget af udhæng/finner"),
        "WinIllum": ("lux", "Dagslys i referencepunkt fra dette vindue"),
        "WinIllum2": ("lux", "Dagslys i sekundært referencepunkt"),
        "ExtIllum": ("lux", "Udvendig belysningsstyrke"),
        "CondRisk1": ("-", "Kondensrisiko mod zonen"),
        "CondRisk2": ("-", "Kondensrisiko bort fra zonen"),
        "VentDPi": ("Pa", "Trykforskel (NatVent)"),
        "VentSpeed": ("m/s", "Indblæsningshastighed (NatVent)"),
        "VentCp": ("-", "Vindtrykskoefficient (NatVent)"),
        "VentOfrac": ("-", "Åbningsgrad (NatVent)"),
        "vbAngle": ("deg", "Lamelhældning"),
    }),
}

# Node values through a construction: T02, T03, ... (count depends on the layers), MCnn/RHnn
# only with the extended moisture model.
NODE_VARIABLE = re.compile(r"^(T|MC|RH)(\d\d)$")
NODE_UNITS = {"T": "°C", "MC": "kg/kg", "RH": "-"}

# TopMean (hourly mean) is what the indoor-climate guidelines evaluate; Co2 for the CO2 limits
DEFAULT_VARIABLES = ["Top", "TopMean", "Co2", "qHeating", "qVenting", "qSunRad", "qPeople", "qLighting", "ExtTmp"]

ENTRY = re.compile(r"^\s*([A-Za-z][A-Za-z0-9]*)\s*(?:\(([^()]*)\)\s*(.*?))?\s*$")


class VariableError(ValueError):
    pass


def result_objects(model) -> dict[str, list[str]]:
    """Result-object ids per group, as they appear inside the parentheses."""
    out = {"outdoor": [OUTDOOR]}
    for group, (otype, _) in GROUPS.items():
        if otype:
            out[group] = [i for i in (field_text(o, "id") for o in model.objects(otype)) if i]
    return out


def unit_of(group: str, variable: str) -> str | None:
    known = GROUPS[group][1].get(variable)
    if known:
        return known[0]
    m = NODE_VARIABLE.match(variable)
    return NODE_UNITS[m.group(1)] if group == "construction" and m else None


def _suggest(word: str, options) -> str:
    options = list(options)
    exact = [o for o in options if o.lower() == word.lower()]
    close = exact or difflib.get_close_matches(word, options, n=3, cutoff=0.6)
    return f" Mente du {' / '.join(close)}?" if close else ""


def resolve(entries: list[str], model) -> list[str]:
    """Turn entries into exact PARAMS entries 'Var(Object)unit'.

    'Top' gives Top for every zone ('ExtTmp' gives the outdoor value); 'Top(ThermalZone183)' or
    'Top(ThermalZone183)°C' gives one. The unit is always taken from the catalogue.
    """
    objects = result_objects(model)
    owner = {o: g for g, ids in objects.items() for o in ids}
    out: list[str] = []
    for raw in entries:
        m = ENTRY.match(raw or "")
        if not m:
            raise VariableError(f"'{raw}' er ikke et variabelnavn. Brug fx 'Top' eller 'Top(ThermalZone183)'.")
        var, obj = m.group(1), m.group(2)
        if obj is None:
            groups = [g for g in ("zone", "outdoor") if var in GROUPS[g][1]]
            if not groups:
                all_names = {v for g in GROUPS.values() for v in g[1]}
                raise VariableError(f"'{var}' findes ikke som zone- eller udevariabel.{_suggest(var, all_names)} "
                                    "Konstruktions- og vinduesvariabler skal have et objekt, fx 'SurfTmp1(Construction6)'.")
            group = groups[0]
            targets = objects[group]
            if not targets:
                raise VariableError(f"Modellen har ingen objekter i gruppen '{group}'.")
        else:
            obj = obj.strip()
            if obj.lower() == "outdoor":
                obj = OUTDOOR
            group = owner.get(obj)
            if group is None:
                raise VariableError(f"Objektet '{obj}' findes ikke i modellen.{_suggest(obj, owner)}")
            targets = [obj]
        unit = unit_of(group, var)
        if unit is None:
            raise VariableError(f"'{var}' findes ikke for {group}-objekter.{_suggest(var, GROUPS[group][1])}")
        out += [f"{var}({t}){unit}" for t in targets]
    return list(dict.fromkeys(out))


def catalogue(model=None, group: str | None = None) -> dict:
    """Short overview for the list_result_variables tool."""
    groups = [group] if group else list(GROUPS)
    unknown = [g for g in groups if g not in GROUPS]
    if unknown:
        raise VariableError(f"Ukendt gruppe '{unknown[0]}'. Grupper: {', '.join(GROUPS)}")
    objects = result_objects(model) if model is not None else {}
    out = {}
    for g in groups:
        entry: dict = {}
        if model is not None:
            ids = objects[g]
            entry["objects"] = ids[:20] + ([f"... {len(ids) - 20} flere"] if len(ids) > 20 else [])
        if group:  # one group asked for: give descriptions
            entry["variables"] = {v: f"{u} – {d}" for v, (u, d) in GROUPS[g][1].items()}
        else:
            entry["variables"] = list(GROUPS[g][1])
        if g == "construction":
            entry["node_variables"] = "T02, T03, ... temperatur i knudepunkter (antal afhænger af lagene); MCnn/RHnn kun med fugtmodellen"
        out[g] = entry
    return out
