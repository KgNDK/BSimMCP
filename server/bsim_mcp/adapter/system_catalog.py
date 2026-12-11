"""Every BSim system type and every control BSim's simulation accepts for it, as data.

Sources (BSim at C:/Development/BSim, read only):
- field order: the _p[] lists in DISMDL/CMPCTL2.h, SYST.h, DIS2.h (BSim 8.26);
- defaults: the GUI's OnNew handlers for a new object (DISMDL/*.cpp, DISVIEW/DEFAULT.CPP);
- which control a system uses: TSBI5/SIMREG.CPP (zone systems), SIMWIN.CPP (window systems),
  HeatPump.cpp, SIMZONE.CPP/SIMBUILD.CPP (build checks). docs/bsim-systems.md has the details.

Deliberate deviations from the GUI's new-object values, each because the GUI value is a
placeholder the user would otherwise inherit unnoticed:
- the main load or size of a system (persons, kW, air change, m3/s) has no default: it must be given;
- heating/cooling set points have no default (the GUI's 25 °C for heating is not a design value);
- HEATING_CTRL min_power 0 for heating and = max_power for cooling (GUI: 0.5 / -0.5 kW whatever
  the system size); LIGHTING task 0 (GUI 0.05 kW of hidden task lighting);
- TIME_DEFINITION and DAY_PROFILE as the GUI makes them are never active (BSim refuses them);
- inlet_air_hum 0.007 kg/kg on INLET/VAV/VAV2/NIGHT_COOL (GUI 0.07, a typo next to ZONE_TEMP_CTRL's 0.007).
- FLOOR_HEAT_CTRL max_surf_temp 29 °C and min_power 0 (GUI 20 °C, which stops floor heating at a
  normal room temperature, and 1 kW);
- NIGHT_COOL_CTRL runs at night (22-07) by default, not in the usage hours.
"""

from __future__ import annotations

from dataclasses import dataclass, field

N = "$"

# tag -> ordered (field, default)
TEMPLATES: dict[str, list[tuple[str, str]]] = {
    # structure
    "SYSTEM": [("id", ""), ("active", "1"), ("has_component", N), ("has_schedule", ""), ("system_type", "")],
    "SCHEDULE": [("id", ""), ("has_control", N), ("has_time_definition", N)],
    "TIME_DEFINITION": [("id", ""), ("hour", ""), ("day", ""), ("week", ""), ("month", ""),
                        ("tariff_class", "0"), ("protect", "0")],
    "DAY_PROFILE": [("id", ""), ("hour", "100%1-24"), ("percent", "100"), ("protect", "0")],
    "DESIGN_PARM": [("id", "DesignParm"), ("ti", "20"), ("tu", "-12"), ("tg", "10"), ("n", "0.17")],
    # people, equipment, infiltration, moisture
    "PEOPLE": [("id", "Standard person"), ("person_heat", "0.1"), ("person_moist", "0.06"), ("protect", "0"),
               ("person_co2", "20.4"), ("person_lat_heat", "0.041")],
    "PEOPLE_LOAD": [("id", ""), ("number_of_people", ""), ("people_type", N)],
    "EQUIPMENT": [("id", ""), ("heat_load", ""), ("part_to_air", "0.5")],
    "INFILTRATION": [("id", ""), ("basic_air_change", ""), ("temp_factor", "0"), ("temp_power", "0.5"),
                     ("wind_factor", "0")],
    "MOISTURE_LOAD": [("id", ""), ("load", "0"), ("evap_model", "0"), ("wind_speed", "0.1"), ("water", N)],
    # lighting
    "LIGHTING": [("id", ""), ("task", "0"), ("general", ""), ("general_lux", "200"), ("light_type", "1"),
                 ("daylight_limit", "0.2"), ("exhaust_part", "0")],
    "LIGHT_CTRL": [("id", ""), ("factor", "1"), ("sun_limit", "0.1"), ("temp_max", "28"), ("solar_limit", "0.2")],
    "DAYLIGHT_CTRL": [("id", ""), ("daylight_level", "200"), ("switch_off", "0"), ("has_control_form", ".DAY_ON_OFF.")],
    # heating and cooling
    "HEATING": [("id", ""), ("max_power", ""), ("fixed_part", "0"), ("part_to_air", "0.6"), ("unit", "0"),
                ("central", ".F.")],
    "COOLING": [("id", ""), ("max_power", ""), ("part_to_air", "0.6"), ("unit", "0"), ("central", ".F.")],
    "HEATING_CTRL": [("id", ""), ("factor", "1"), ("set_point", ""), ("design_temp", "-12"), ("min_power", "0"),
                     ("te_min", "17"), ("sensor", N)],
    "FLOOR_HEAT_CTRL": [("id", ""), ("factor", "1"), ("set_point", ""), ("design_temp", "-12"), ("min_power", "0"),
                        ("te_min", "17"), ("max_surf_temp", "29"), ("layer", "0"), ("l", "1"), ("ls", "0.5"),
                        ("prog_id", ""), ("rs", "0"), ("destination", N)],
    "FAN_COIL_CTRL": [("id", ""), ("factor", "1"), ("set_point", ""), ("design_temp", "26"), ("temp_coil", "5")],
    # floor heating / cooling (water based, BSimFht)
    "FLOOR_HT": [("id", ""), ("max_area", "10"), ("size1", "0"), ("size2", "0"), ("pipe_dist", "0.3"),
                 ("pipe_ext_diam", "0.015"), ("pipe_wall_thick", "0.001"), ("pipe_wall_thc", "0.7"), ("layer", ""),
                 ("has_pipe_surf_type", ".OTHER_TYPE."), ("destination", N)],
    "FLOOR_HT_CTRL": [("id", ""), ("has_mode", ".COOL_BASIC."), ("heat_data", N), ("cool_data", N),
                      ("zone_sensor", N)],
    "FHT_DATA": [("id", ""), ("set_point", "22"), ("max_water_temp", "40"), ("min_out_temp", "-5"),
                 ("min_water_temp", "25"), ("max_out_temp", "15"), ("design_flow_rate", "0.1"), ("auto_switch", ".F."),
                 ("delta_temp", "-0.5"), ("delta_dp_temp", "-10"), ("active", ".T.")],
    # heat pump (post-processing of the zone's heat demand)
    "HEAT_PUMP": [("id", ""), ("has_type", ".HP_TYPE_ROOM."), ("heating", N), ("dhw", N)],
    "HP_CMP": [("id", ""), ("nom_eff", "0"), ("nom_cop", "0"), ("rel_cop50", "1"), ("temp_cold", "0"),
               ("temp_warm", "35"), ("has_type_warm", ".HP_ROOM."), ("has_type_cold", ".HP_GROUND.")],
    # venting (windows/natural ventilation)
    "VENTING": [("id", ""), ("basic_air_change", ""), ("temp_factor", "0.1"), ("temp_power", "0.5"),
                ("wind_factor", "0.2"), ("max_air_change", "5"), ("natvent", "0"), ("max_wind", "0"),
                ("has_venting_geometry", N), ("sensor", N)],
    "VENTING_CTRL": [("id", ""), ("set_point", "23"), ("factor", "1"), ("set_point_co2", "0")],
    # mixing
    "MIXING": [("id", ""), ("air_flow", ""), ("air_source", N)],
    "MIXING_CTRL": [("id", ""), ("temp_limit", "20"), ("temp_difference", "0"), ("min_outdoor_temp", "5"),
                    ("factor", "1"), ("has_profile", N)],
    # mechanical ventilation
    "VENTILATION": [("id", ""), ("max_heating_power", "2"), ("max_cooling_power", "0"), ("surface_temp", "5"),
                    ("max_humidifier_output", "0"), ("central_cool", ".F."), ("central_heat", ".F."),
                    ("has_input_fan", N), ("has_output_fan", N), ("has_recovery_unit", N), ("air_source", N)],
    "FAN": [("id", ""), ("supply", ""), ("pressure_rise", "900"), ("efficiency", "0.7"), ("part_to_air", "0.5")],
    "RECOVERING_UNIT": [("id", ""), ("max_heat", "0.6"), ("min_heat", "0"), ("max_cool", "0"),
                        ("max_effectiveness", "0.6")],
    "ZONE_TEMP_CTRL": [("id", ""), ("part_of_nom_flow", "1"), ("min_air_temp", "17"), ("max_air_temp", "40"),
                       ("heating_set_point", "22"), ("cooling_set_point", "25"), ("inlet_air_hum", "0.007"),
                       ("inlet_zone", N)],
    "INLET_CTRL": [("id", ""), ("part_of_nom_flow", "1"), ("te1", "-12"), ("tinl1", "26"), ("te2", "8"),
                   ("tinl2", "22"), ("slope_before1", "0"), ("slope_after2", "0"), ("inlet_air_hum", "0.007")],
    "VAV_CTRL": [("id", ""), ("max_factor", "3"), ("min_inlet_air_temp", "16"), ("air_set_point", "20"),
                 ("cooling_set_point", "24"), ("inlet_air_hum", "0.007"), ("max_inlet_air_temp", "50"),
                 ("co2_set_point", "0")],
    "VAV2_CTRL": [("id", ""), ("max_factor", "3"), ("te1", "-12"), ("tinl1", "26"), ("te2", "8"), ("tinl2", "22"),
                  ("slope_before1", "0"), ("slope_after2", "0"), ("min_inlet_air_temp", "16"),
                  ("air_set_point", "20"), ("cooling_set_point", "24"), ("inlet_air_hum", "0.007"),
                  ("max_inlet_air_temp", "50"), ("co2_set_point", "0")],
    "MOISTURE_CTRL": [("id", ""), ("part_of_nom_flow", "1"), ("min_inlet_temp", "12"), ("reheating_set_point", "21"),
                      ("dehumidify_set_point", "60"), ("humidify_set_point", "30")],
    "NIGHT_COOL_CTRL": [("id", ""), ("part_of_nom_flow", "1"), ("top_set_point", "21"), ("top_te_dif", "3"),
                        ("top_setp_dif", "3"), ("min_inlet_air_temp", "14"), ("inlet_air_hum", "0.007"),
                        ("vent_components", "31"), ("sensor", N), ("sensor_const", N)],
    "RAC_CTRL": [("id", ""), ("min_supply_ratio", "0"), ("min_return_ratio", "0"), ("max_return_ratio", "1"),
                 ("setp_co2", "400"), ("setp_hum", "30"), ("setp_dehum", "70"), ("min_inlet_temp", "17"),
                 ("max_inlet_temp", "30"), ("setp_temp", "20"), ("tropical", "0")],
    "NVVK_CTRL": [("id", ""), ("vav_max", "12"), ("min_inlet_temp", "19"), ("dt", "50"), ("setp", "21"),
                  ("max_water_temp", "70")],
    # window systems
    "SHADING": [("id", ""), ("coefficient", "0.5"), ("max_sun", "150"), ("max_wind", "10"), ("placement", "0"),
                ("refl", "0.5"), ("transm", "0.5"), ("slat_width", "0.05"), ("slat_dist", "0.042"),
                ("shad_table", ""), ("has_shading_type", ".SH_SIMPLE.")],
    "SHADING_CTRL": [("id", ""), ("factor", "0.5"), ("sun_limit", "0.4"), ("max_temp", "23"), ("sf4", "0.05"),
                     ("delta_sun", "50"), ("max_sun", "150"), ("has_control_form", ".CONTINUOUS_FORM.")],
    "SENSOR_CTRL": [("id", ""), ("shade_on", "10000"), ("shade_off", "2000"), ("sf4_on", "0.05"), ("sf4_off", "1"),
                    ("factor", "0.5")],
    "BLIND_CTRL": [("id", ""), ("irrad_on", "150"), ("irrad_off", "100"), ("angle_open", "0"), ("angle_closed", "45"),
                   ("over_close_angle", "0"), ("cut_off_strategy", ".F."), ("activate", "0"), ("has_ref_point", N)],
    "GLARE_CTRL": [("id", ""), ("max_illum", "13000"), ("min_illum", "200"), ("max_vdp", "0.4"), ("rp_eye", N),
                   ("rp_work", N)],
    "SHUTTER": [("id", ""), ("r_value", "0.2"), ("transmittance", "0")],
    "TEMP_CTRL": [("id", ""), ("temp_limit", "5"), ("sf4", "0")],
}

# Values that differ by role from the tag's template.
ROLE_DEFAULTS: dict[tuple[str, str], dict[str, str]] = {
    ("FAN", "has_output_fan"): {"pressure_rise": "600", "efficiency": "0.75"},
    ("FHT_DATA", "cool_data"): {"set_point": "26", "max_water_temp": "23", "min_out_temp": "24",
                                "min_water_temp": "16", "max_out_temp": "33", "delta_dp_temp": "-5"},
    ("HP_CMP", "dhw"): {"rel_cop50": "0", "temp_warm": "55"},
}

ENUMS: dict[tuple[str, str], list[str]] = {
    ("DAYLIGHT_CTRL", "has_control_form"): [".DAY_ON_OFF.", ".DAY_STEP2.", ".DAY_STEP3.", ".DAY_STEP4.",
                                            ".DAY_CONT.", ".DAY_USER."],
    ("FLOOR_HT", "has_pipe_surf_type"): [".OTHER_TYPE.", ".G_TYPE."],
    ("FLOOR_HT_CTRL", "has_mode"): [".COOL_BASIC.", ".HEAT_BASIC.", ".H_SUP.", ".H_AV."],
    ("HEAT_PUMP", "has_type"): [".HP_TYPE_DHW.", ".HP_TYPE_ROOM.", ".HP_TYPE_COMB.", ".HP_TYPE_DUO."],
    ("HP_CMP", "has_type_warm"): [".HP_ROOM.", ".HP_INLET.", ".HP_HEAT."],
    ("HP_CMP", "has_type_cold"): [".HP_GROUND.", ".HP_OUTLET.", ".HP_OUTDOOR."],
    ("SHADING", "has_shading_type"): [".SH_SIMPLE.", ".SH_VB.", ".SH_SCREEN.", ".SH_CURTAIN."],
    ("SHADING_CTRL", "has_control_form"): [".CONTINUOUS_FORM.", ".ON_OFF_FORM.", ".ON_HALF_OFF_FORM."],
}
BOOLS = {"central", "central_cool", "central_heat", "auto_switch", "active", "cut_off_strategy"}
TEXTS = {"prog_id", "shad_table"}
INTS = {"unit", "natvent", "evap_model", "light_type", "placement", "vent_components", "tropical", "layer",
        "activate", "protect", "percent"}

# Reference fields a caller may set: field -> allowed target tags.
REF_TARGETS: dict[str, tuple[str, ...]] = {
    "sensor": ("THERMAL_ZONE",), "inlet_zone": ("THERMAL_ZONE",), "zone_sensor": ("THERMAL_ZONE",),
    "air_source": ("THERMAL_ZONE", "ROOM"), "people_type": ("PEOPLE",),
    "destination": ("CONSTRUCTION",), "water": ("CONSTRUCTION", "WINDOOR"),
    "sensor_const": ("CONSTRUCTION", "WINDOOR"), "has_ref_point": ("REF_POINT",),
    "rp_eye": ("REF_POINT",), "rp_work": ("REF_POINT",), "has_venting_geometry": ("VENTING_GEOMETRY",),
}

USAGE = {"hour": "9-17", "day": "1-5", "week": "", "month": "1-12"}      # Mon-Fri 8-17
ALWAYS = {"hour": "1-24", "day": "1-7", "week": "", "month": "1-12"}
NIGHT = {"hour": "1-7 23-24", "day": "1-7", "week": "", "month": "1-12"}  # 22:00-07:00


@dataclass(frozen=True)
class Control:
    tag: str
    aliases: tuple[str, ...]
    meaning: str
    parts: dict = field(default_factory=dict)          # field -> tag of an object made with it
    required: dict = field(default_factory=dict)       # field -> what it is
    defaults: dict = field(default_factory=dict)       # this system's values for the control
    when: dict | None = None                           # default time, when not the system's


@dataclass(frozen=True)
class Kind:
    system_type: str
    name: str                    # SYSTEM/id BSim gives a new system of this type
    component: str
    controls: tuple[Control, ...]  # the first is the default
    when: dict
    aliases: tuple[str, ...] = ()
    owner: str = "zone"          # 'zone' (THERMAL_ZONE/has_service) or 'window' (WINDOOR/has_service)
    required: dict = field(default_factory=dict)        # component field -> what it is
    parts: dict = field(default_factory=dict)           # component field -> tag of an object made with it
    defaults: dict = field(default_factory=dict)
    note: str = ""


DAY = Control("DAY_PROFILE", ("day_profile", "dagprofil", "profile", "profil"),
              "percent per hour of the load (profile), within the time definition")
THERMOSTAT_H = Control("HEATING_CTRL", ("thermostat", "heating_ctrl", "termostat"),
                       "operative-temperature thermostat; power from min_power at te_min to max_power at design_temp",
                       required={"set_point": "heating set point, °C operative"})
THERMOSTAT_C = Control("HEATING_CTRL", ("thermostat", "heating_ctrl", "cooling_ctrl", "termostat"),
                       "cooling when the operative temperature is above set_point",
                       required={"set_point": "cooling set point, °C operative"},
                       defaults={"design_temp": "26", "te_min": "10"})

KINDS: dict[str, Kind] = {
    "people": Kind(".PEOP_SYS.", "PeopleLoad", "PEOPLE_LOAD", (DAY,), USAGE,
                   ("person", "personer", "persons", "people_load", "peop_sys"),
                   required={"number_of_people": "number of people in the zone"},
                   parts={"people_type": "PEOPLE"}),
    "equipment": Kind(".EQUIP_SYS.", "Equipment", "EQUIPMENT", (DAY,), USAGE, ("udstyr", "equip_sys"),
                      required={"heat_load": "kW for the whole zone"}),
    "infiltration": Kind(".INFILT_SYS.", "Infiltration", "INFILTRATION", (DAY,), ALWAYS, ("infilt_sys",),
                         required={"basic_air_change": "air changes per hour (h-1)"},
                         note="Only the last active infiltration system of a zone counts in BSim."),
    "moisture": Kind(".MOISTURE_SYS.", "MoistureLoad", "MOISTURE_LOAD", (DAY,), ALWAYS,
                     ("moisture_load", "fugt", "fugtbelastning", "moisture_sys"),
                     note="evap_model 0: load kg/h x profile; 1 Shah / 2 Smith (pool): evaporation from the "
                          "construction 'water'"),
    "lighting": Kind(".LIGHT_SYS.", "Lighting", "LIGHTING", (
        Control("LIGHT_CTRL", ("light", "light_ctrl", "lys", "standard"),
                "general light on when the solar gain is below the limit; off when sunny and warm"),
        Control("DAYLIGHT_CTRL", ("daylight", "dagslys", "daylight_ctrl"),
                "general light dimmed/switched by the daylight level (needs daylight factors on the zone's "
                "windows, WINDOOR sf1-sf3, from BSim's daylight calculation)"),
    ), USAGE, ("light", "lys", "belysning", "light_sys"), required={"general": "general lighting, kW for the zone"}),
    "heating": Kind(".HEAT_SYS.", "Heating", "HEATING", (
        THERMOSTAT_H,
        Control("FLOOR_HEAT_CTRL", ("floor", "floor_heat", "gulvvarme", "floor_heat_ctrl", "radiant"),
                "heat (or with negative max_power: cooling) put into a layer of a construction (destination) or "
                "radiated from its surface (layer 0)",
                required={"set_point": "set point, °C operative",
                          "destination": "the floor/ceiling construction in the zone"}),
    ), ALWAYS, ("heat", "varme", "opvarmning", "heat_sys"), required={"max_power": "kW (unit=0) or W/m2 (unit=1)"}),
    "cooling": Kind(".COOL_SYS.", "Cooling", "COOLING", (
        THERMOSTAT_C,
        Control("FAN_COIL_CTRL", ("fan_coil", "fancoil", "fan_coil_ctrl"),
                "fan coil: on above set_point (operative), capacity scales with zone air temperature between "
                "temp_coil and design_temp", required={"set_point": "cooling set point, °C operative"}),
    ), ALWAYS, ("cool", "køling", "koeling", "cool_sys"), required={"max_power": "kW, negative (e.g. -2)"}),
    "venting": Kind(".VENTING_SYS.", "Venting", "VENTING", (
        Control("VENTING_CTRL", ("venting", "venting_ctrl", "udluftning", "standard"),
                "open when operative temperature > set_point (and > outdoor) or CO2 > set_point_co2"),
    ), USAGE, ("udluftning", "natural_ventilation", "naturlig ventilation", "venting_sys"),
        required={"basic_air_change": "air changes per hour (h-1) when venting"},
        note="natvent 1-5 = natural ventilation through the windows' opening fraction (WINDOOR a_frac, "
             "default 0 = closed); 0 = empirical model from basic_air_change"),
    "ventilation": Kind(".VENTILATION_SYS.", "Ventilation", "VENTILATION", (
        Control("ZONE_TEMP_CTRL", ("zone_temp", "zonetemp", "zone_temp_ctrl", "standard", "konstant"),
                "constant air volume; inlet temperature regulated to hold the zone between the set points"),
        Control("INLET_CTRL", ("inlet", "inlet_ctrl", "indblæsning", "kurve"),
                "constant air volume; inlet temperature from an outdoor-temperature curve"),
        Control("VAV_CTRL", ("vav", "vav_ctrl"),
                "variable air volume up to max_factor x supply on temperature (and CO2 when co2_set_point > 0)"),
        Control("VAV2_CTRL", ("vav2", "vav2_ctrl"), "VAV with an outdoor-compensated inlet curve"),
        Control("MOISTURE_CTRL", ("moisture", "fugt", "moisture_ctrl"),
                "humidify/dehumidify to the RH set points, reheat to reheating_set_point"),
        Control("NIGHT_COOL_CTRL", ("night_cool", "natkøling", "natkoeling", "night_cool_ctrl"),
                "night cooling: runs while the zone is warmer than top_set_point (default time 22-07 every day)",
                when=NIGHT),
        Control("RAC_CTRL", ("rac", "rac_ctrl", "recirculation"),
                "return-air control: supply = min_supply_ratio x supply, return air up to max_return_ratio, "
                "more fresh air above setp_co2, (de)humidification to setp_hum/setp_dehum",
                required={"min_supply_ratio": "share of FAN supply always supplied, 0-1 (0 = no air)"}),
        Control("NVVK_CTRL", ("nvvk", "nvvk_ctrl"), "VAV with water heating coil (NVVK)"),
    ), USAGE, ("mekanisk ventilation", "ventilation_sys", "mechanical"),
        required={"supply": "supply air in m3/s (FAN/supply, e.g. 0.05 = 50 l/s)"},
        parts={"has_input_fan": "FAN", "has_output_fan": "FAN", "has_recovery_unit": "RECOVERING_UNIT"},
        note="Only the last active ventilation system of a zone counts in BSim."),
    "mixing": Kind(".MIX_SYS.", "Mixing", "MIXING", (
        Control("MIXING_CTRL", ("mixing", "mixing_ctrl", "standard"),
                "air from air_source when the conditions are met; profile (optional) multiplies the flow",
                parts={"has_profile": "DAY_PROFILE"}),
    ), ALWAYS, ("blanding", "luftblanding", "mix", "mix_sys"),
        required={"air_flow": "m3/s from air_source", "air_source": "the zone the air comes from"}),
    "floor_heating": Kind(".FLOORHT_SYS.", "Floor Heating/Cooling", "FLOOR_HT", (
        Control("FLOOR_HT_CTRL", ("floor_ht", "floor_ht_ctrl", "standard", "vand"),
                "water temperature from outdoor-temperature curves for heating (heat_data) and cooling (cool_data)",
                parts={"heat_data": "FHT_DATA", "cool_data": "FHT_DATA"}),
    ), ALWAYS, ("floorht", "floor heating", "gulvvarme", "gulvkøling", "floorht_sys", "floor_ht"),
        required={"destination": "the floor/ceiling construction in the zone with the pipes",
                  "layer": "layer index from the zone side (pipes between layer-1 and layer), >= 1"},
        note="Water-based floor heating/cooling needs BSimFht.dll (installed with BSim)."),
    "heat_pump": Kind(".HEAT_PUMP_SYS.", "Heat Pump", "HEAT_PUMP", (DAY,), ALWAYS,
                      ("varmepumpe", "heatpump", "heat_pump_sys"),
                      required={"nom_eff": "nominal heat output, kW (HP_CMP heating)",
                                "nom_cop": "nominal COP (HP_CMP heating)"},
                      parts={"heating": "HP_CMP", "dhw": "HP_CMP"},
                      note="Post-processing only: computes the heat pump's heat (qHeatPump) and electricity "
                           "(qHeatPumpEl) from the zone's heat demand; zone temperatures are unchanged. Needs the "
                           "project's design parameters (DIS_PROJECT/has_design_parm), made if missing."),
    "shading": Kind(".SHADING_SYS.", "SolarShading", "SHADING", (
        Control("SHADING_CTRL", ("shading", "shading_ctrl", "sol", "standard"),
                "drawn when the solar gain is above sun_limit and the zone warmer than max_temp"),
        Control("SENSOR_CTRL", ("sensor", "sensor_ctrl", "lux"),
                "drawn when the exterior illuminance on the window is above shade_on, away below shade_off"),
        Control("BLIND_CTRL", ("blind", "blind_ctrl", "persienne", "lameller"),
                "venetian blind: slat angle from the transmitted irradiance (needs a REF_POINT with daylight "
                "factors for the window)"),
        Control("GLARE_CTRL", ("glare", "glare_ctrl", "blænding"),
                "drawn on visual discomfort probability (needs REF_POINTs with daylight factors)"),
    ), ALWAYS, ("solafskærmning", "solafskaermning", "afskærmning", "shading_sys", "solar_shading"), owner="window"),
    "shutter": Kind(".SHUTTER_SYS.", "Shutter", "SHUTTER", (
        Control("TEMP_CTRL", ("temp", "temp_ctrl", "temperature", "standard"),
                "closed in the scheduled hours when the outdoor temperature is below temp_limit"),
    ), ALWAYS, ("skodde", "skodder", "shutters", "shutter_sys"), owner="window",
        note="sf4 is the daylight factor with the shutter closed; 0 = no daylight in the scheduled hours."),
}

NOT_SIMULATED = {
    "window_opening": ("vinduesåbning", "winreg", "winreg_sys", "window_reg", "regulation", "window opening",
                       "vinduesregulering"),
}
WINDOW_OPENING_HELP = ("BSim's window-regulation system (.WINREG_SYS.) is not used by the simulation (TSBI5 has "
                       "no reference to it). Window opening is simulated as venting with natural ventilation: "
                       "add_system kind='venting' with values natvent 1-5 and a set point, and set the windows' "
                       "opening fraction WINDOOR/a_frac (0-1) with set_value.")
