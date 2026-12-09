"""Limits from the Danish indoor-climate industry guidelines, as data with page references.

Sources (extracts with quotes in docs/reference/):
  BVI   = Branchevejledning for indeklima – Nybyggeri og Renovering (2025), PDF page numbers
  SKOLE = Branchevejledning for indeklima i skoler (2021), PDF page numbers
Only values stated in the guidelines are used; derived values say so.
"""

from __future__ import annotations

from dataclasses import dataclass, field

BVI = "Branchevejledning for indeklima, nybyggeri og renovering"
SKOLE = "Branchevejledning for indeklima i skoler"

# room type -> category
ROOM_TYPES = {
    "klasselokale": "skole",
    "grupperum": "skole",
    "kontor": "erhverv",
    "storrumskontor": "erhverv",
    "mødelokale": "erhverv",
    "daginstitution": "erhverv",
    "bolig": "bolig",
}
ALIASES = {"moedelokale": "mødelokale", "modelokale": "mødelokale", "klasserum": "klasselokale",
           "undervisningslokale": "klasselokale", "gruppeareal": "grupperum", "kontor_flere": "storrumskontor",
           "børnehave": "daginstitution", "vuggestue": "daginstitution", "boligrum": "bolig"}

CLASSES = {
    "erhverv": ("minimum", "renovering", "standard", "skaerpet"),
    "skole": ("minimum", "br18", "standard", "standard+"),
    "bolig": ("renovering", "standard", "skaerpet"),
}
CLASS_ALIASES = {"skærpet": "skaerpet", "standard_plus": "standard+", "standardplus": "standard+"}


def normalize_room_type(t: str) -> str:
    k = (t or "").strip().lower()
    k = ALIASES.get(k, k)
    if k not in ROOM_TYPES:
        raise ValueError(f"Ukendt rumtype '{t}'. Brug en af: {', '.join(ROOM_TYPES)}")
    return k


def normalize_class(category: str, c: str | None) -> str:
    k = CLASS_ALIASES.get((c or "standard").strip().lower(), (c or "standard").strip().lower())
    if category == "skole" and k == "skaerpet":
        k = "standard+"
    if category != "skole" and k == "standard+":
        k = "skaerpet"
    if k not in CLASSES[category]:
        raise ValueError(f"Klasse '{c}' findes ikke for {category}. Brug en af: {', '.join(CLASSES[category])}")
    return k


@dataclass(frozen=True)
class Ref:
    doc: str
    page: str

    def __str__(self) -> str:
        return f"{self.doc}, s. {self.page} (PDF)"


# ---- temperature ranges (operative), by period: summer 5-9, transition 4+10, winter 11-3 ----------

PERIOD_OF_MONTH = {**{m: "sommer" for m in (5, 6, 7, 8, 9)}, 4: "overgang", 10: "overgang",
                   **{m: "vinter" for m in (11, 12, 1, 2, 3)}}

TEMPERATURE = {  # (category, class) -> {period: (lower, upper)}
    ("erhverv", "minimum"): {"sommer": (22.0, 27.0), "overgang": (21.0, 27.0), "vinter": (21.0, 25.0)},
    ("erhverv", "renovering"): {"sommer": (22.0, 27.0), "overgang": (21.0, 27.0), "vinter": (21.0, 25.0)},
    ("erhverv", "standard"): {"sommer": (22.0, 26.0), "overgang": (21.0, 26.0), "vinter": (21.0, 24.5)},
    ("erhverv", "skaerpet"): {"sommer": (22.5, 25.5), "overgang": (21.0, 25.5), "vinter": (21.0, 24.0)},
    ("skole", "standard+"): {"sommer": (22.0, 25.5), "overgang": (21.0, 25.5), "vinter": (21.0, 24.5)},
    ("skole", "standard"): {"sommer": (22.0, 26.0), "overgang": (21.0, 26.0), "vinter": (21.0, 24.5)},
    # BR18 column: only the upper limit 26 °C is given; lower limits taken from Standard
    ("skole", "br18"): {"sommer": (22.0, 26.0), "overgang": (21.0, 26.0), "vinter": (21.0, 26.0)},
    # Minimum winter is blank for classrooms ("kan ikke fraviges"), so Standard's 24.5 applies
    ("skole", "minimum"): {"sommer": (22.0, 26.5), "overgang": (21.0, 26.5), "vinter": (21.0, 24.5)},
    ("bolig", "renovering"): {"sommer": (22.0, 28.0), "overgang": (20.0, 28.0), "vinter": (20.0, 27.0)},
    ("bolig", "standard"): {"sommer": (22.0, 27.0), "overgang": (21.0, 27.0), "vinter": (21.0, 26.0)},
    ("bolig", "skaerpet"): {"sommer": (22.0, 26.0), "overgang": (21.0, 26.0), "vinter": (21.0, 25.0)},
}
TEMPERATURE_REF = {"erhverv": Ref(BVI, "55"), "skole": Ref(SKOLE, "34-35"), "bolig": Ref(BVI, "28")}

# tolerated hours above upper / upper+1 °C: (apr-oct, nov-mar); None = no limit
TOLERANCE = {
    "erhverv": {"apr-okt": (100, 25), "nov-mar": (50, 10)},  # 5 days/week; 7 days: 140/35, 70/14
    "skole": {"apr-okt": (100, 25), "nov-mar": (50, 10)},
    "bolig": {"apr-okt": (100, 25), "nov-mar": None},  # skaerpet: 50 h in winter
}
TOLERANCE_7DAYS = {"apr-okt": (140, 35), "nov-mar": (70, 14)}
TOLERANCE_REF = {"erhverv": Ref(BVI, "56"), "skole": Ref(SKOLE, "37"), "bolig": Ref(BVI, "28")}
HOLIDAY_DEDUCTION = (8, 3)  # hours per summer-holiday week removed (BVI p.167-168, SKOLE p.38)

# ---- ventilation ----------------------------------------------------------------------------------

LS_PER_PERSON = {  # minimum l/s per person
    ("erhverv", "minimum"): 7.1, ("erhverv", "renovering"): 5.2,
    ("erhverv", "standard"): 9.4, ("erhverv", "skaerpet"): 9.4,
    ("skole", "standard+"): 9.4, ("skole", "standard"): 9.4, ("skole", "br18"): 9.4, ("skole", "minimum"): 7.1,
}
LS_PER_PERSON_REF = {"erhverv": Ref(BVI, "64"), "skole": Ref(SKOLE, "34-35")}
# BR18 column in the school tables is blank for l/s; 9.4 follows from its 1000 ppm (SKOLE p.40, Tabel 6)

CO2_MAX_PPM = {
    ("erhverv", "minimum"): 1200, ("erhverv", "renovering"): 1499,
    ("erhverv", "standard"): 1000, ("erhverv", "skaerpet"): 1000,
    ("skole", "standard+"): 1000, ("skole", "standard"): 1000, ("skole", "br18"): 1000, ("skole", "minimum"): 1200,
}
CO2_OUTDOOR_PPM = 400  # the limits are stated at 400 ppm outdoors
CO2_REF = {"erhverv": Ref(BVI, "64"), "skole": Ref(SKOLE, "34-35")}

BOLIG_LS_PER_M2 = 0.30  # all classes (BVI p.39, p.110)
BOLIG_LS_PER_PERSON = {"standard": 5.0, "skaerpet": 7.0}  # standard: either/or; skaerpet: both

# ---- loads ----------------------------------------------------------------------------------------

PERSON_HEAT_W = {  # (min, typical) dry heat per person
    "erhverv": (100.0, Ref(BVI, "57, 194")),
    "skole": (100.0, Ref(SKOLE, "55")),
    "daginstitution": (60.0, Ref(BVI, "195")),  # children
}

M2_PER_PERSON = {  # room type -> (min, max, ref) when no furnishing plan
    "storrumskontor": (5.0, 10.0, Ref(BVI, "198")),
    "mødelokale": (2.0, 3.0, Ref(BVI, "199")),
    "klasselokale": (2.0, 2.0, Ref(SKOLE, "39, 101")),  # 28 pupils + 2 teachers in 60 m²
    "grupperum": (2.0, 2.0, Ref(SKOLE, "35")),
}

LIGHTING_W_M2 = (4.0, 8.0, Ref(BVI, "195"))  # LED 4-6, fluorescent 6-8 W/m²
EQUIPMENT_W_PER_WORKSTATION = (80.0, Ref(BVI, "195"))
BOLIG_LOADS = {"people_w_m2": 1.5, "equipment_w_m2": 3.5, "ref": Ref(BVI, "102")}
BOLIG_INFILTRATION_REF = Ref(BVI, "101")
BOLIG_VENTING_REF = Ref(BVI, "103")  # BSim: 24 °C factor 0.5, 25 °C factor 1
WEATHER_REF = {"erhverv": Ref(BVI, "57"), "skole": Ref(SKOLE, "36, 101"), "bolig": Ref(BVI, "102")}
TOPMEAN_REF = Ref(BVI, "169")


@dataclass
class Rules:
    room_type: str
    category: str
    klass: str
    temperature: dict = field(default_factory=dict)

    @classmethod
    def of(cls, room_type: str, klass: str | None = None) -> "Rules":
        rt = normalize_room_type(room_type)
        cat = ROOM_TYPES[rt]
        k = normalize_class(cat, klass)
        return cls(rt, cat, k, TEMPERATURE[(cat, k)])
