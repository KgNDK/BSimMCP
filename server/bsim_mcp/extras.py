"""MCP prompts (slash commands in Claude Code) and argument completions.

Registered on server.mcp when the server module is imported. A prompt only writes the request
for Claude; the work is done by the tools, so the prompts stay short."""

from __future__ import annotations

import os
import string
from pathlib import Path
from typing import Annotated

from mcp.types import Completion, PromptReference, ResourceTemplateReference
from pydantic import Field

from bsim_mcp.adapter import guidelines as G
from bsim_mcp.server import mcp

MODEL_SUFFIXES = (".xml", ".disxml", ".bsimxml")
MAX_VALUES = 100

ModelPath = Annotated[str, Field(description="Fuld sti til modellen (.xml, .disxml eller .bsimxml)")]
RoomTypes = Annotated[str, Field(description="Rumtype pr. zone, fx 'ThermalZone1=kontor, ThermalZone2=klasselokale'. "
                                             "Tom: Claude spørger")]


def _room_types_text(rumtyper: str) -> str:
    rumtyper = rumtyper.strip()
    if not rumtyper:
        return ("Jeg har ikke angivet rumtyper: vis mig zonerne (list_zones) og spørg, hvad hver zone er, før du "
                f"tjekker. Mulige rumtyper: {', '.join(G.ROOM_TYPES)}.")
    return f"Rumtyper: {rumtyper}."


# ---- prompts -------------------------------------------------------------------------------------

@mcp.prompt(name="simuler", title="Simulér og vis nøgletal")
def simuler(model: ModelPath) -> str:
    """Beskriv modellen kort, simulér den og vis nøgletallene pr. zone."""
    return (f"Beskriv kort BSim-modellen {model} (describe_model), simulér den (run_simulation), og vis "
            "nøgletallene pr. zone i en tabel (summarize_results): temperaturer, timer over 26 og 27 °C og energi. "
            "Nævn det, der ser forkert ud.")


@mcp.prompt(name="tjek", title="Tjek mod branchevejledningen")
def tjek(model: ModelPath, rumtyper: RoomTypes = "",
         klasse: Annotated[str, Field(description="Klasse, fx standard (tom: standard)")] = "") -> str:
    """Tjek modellens input mod branchevejledningen for indeklima, og efter en kørsel overtemperatur og CO₂."""
    k = f" Klasse: {klasse.strip()}." if klasse.strip() else ""
    return (f"Tjek BSim-modellen {model} mod branchevejledningen for indeklima. {_room_types_text(rumtyper)}{k} "
            "Kør check_model, ret ikke noget endnu, og vis fejl og advarsler med kilde og det BSim-felt, der skal "
            "rettes. Spørg derefter, om du skal simulere og vurdere overtemperatur og CO₂ (check_results).")


@mcp.prompt(name="rapport", title="Word-rapport af en kørsel")
def rapport(korsel: Annotated[str, Field(description="Kørselsmappen (run_dir) fra run_simulation")],
            rumtyper: RoomTypes = "",
            variation: Annotated[str, Field(description="Valgfri variationsmappe, der skal med")] = "") -> str:
    """Lav en Word-rapport af en færdig kørsel, evt. med en parametervariation."""
    v = f" Tag variationen {variation.strip()} med." if variation.strip() else ""
    return (f"Lav en Word-rapport (make_report) af kørslen {korsel}. {_room_types_text(rumtyper)}{v} "
            "Giv mig stien til rapporten og de tre vigtigste pointer fra den.")


@mcp.prompt(name="sammenlign", title="Sammenlign to modeller eller kørsler")
def sammenlign(a: Annotated[str, Field(description="Første model eller kørselsmappe")],
               b: Annotated[str, Field(description="Anden model eller kørselsmappe")]) -> str:
    """Sammenlign to modeller (hvad er ændret, og hvad betyder det) eller to kørsler."""
    return (f"Sammenlign {a} og {b}. Er det modeller, så vis forskellen (diff_models), simulér begge og "
            "sammenlign nøgletallene. Er det kørselsmapper, så sammenlign nøgletallene (summarize_results). "
            "Vis det i én tabel med forskellen, og forklar den vigtigste forskel med én sætning.")


@mcp.prompt(name="variation", title="Parametervariation")
def variation(model: ModelPath,
              parametre: Annotated[str, Field(description="Hvad der skal varieres, fx 'personer 1-11, "
                                                          "infiltration 0,05-0,35'")],
              modeller: Annotated[str, Field(description="Antal modeller (tom: Claude foreslår)")] = "") -> str:
    """Lav og kør en parametervariation, og vis hvad der betyder mest."""
    n = f" med {modeller.strip()} modeller" if modeller.strip() else ""
    return (f"Lav en parametervariation af {model}{n}: {parametre}. Find de rigtige felter, vis mig parametrene, "
            "før du kører, test et par modeller først, kør resten, og vis følsomheden (variation_results). "
            "Spørg mig, hvilke nøgletal og hvilken tid (alle timer eller brugstid) jeg vil se.")


@mcp.prompt(name="oprydning", title="Ryd op i kørsler")
def oprydning(mappe: Annotated[str, Field(description="Mappe med modeller og deres kørsler")]) -> str:
    """Vis hvor meget kørsler fylder, og ryd op efter accept."""
    return (f"Vis hvor meget kørsler, variationer og søgninger fylder i {mappe} (list_runs). Foreslå, hvad der kan "
            "ryddes op (clean_runs), vis prøvevisningen, og slet kun, når jeg har sagt ja.")


# ---- completions ---------------------------------------------------------------------------------

def _complete_path(value: str, want: str) -> list[str]:
    """Paths that start with value. want: 'model' (model files and folders), 'run', 'variation'
    (folders, the matching ones first) or 'dir'."""
    if not value:
        return [f"{d}:\\" for d in string.ascii_uppercase if os.path.isdir(f"{d}:\\")][:MAX_VALUES]
    p = Path(os.path.expanduser(value))
    folder, stem = (p, "") if value.endswith(("\\", "/")) else (p.parent, p.name)
    try:
        entries = sorted(folder.iterdir(), key=lambda e: e.name.lower())
    except OSError:
        return []
    marker = {"run": "run.json", "variation": "variation.json"}.get(want)
    hits, rest = [], []
    for e in entries:
        if not e.name.lower().startswith(stem.lower()) or e.name.startswith("."):
            continue
        try:
            is_dir = e.is_dir()
        except OSError:
            continue
        if is_dir:
            (hits if marker and (e / marker).is_file() else rest).append(str(e) + ("" if marker and (e / marker).is_file() else os.sep))
        elif want == "model" and e.suffix.lower() in MODEL_SUFFIXES:
            hits.append(str(e))
    return (hits + rest)[:MAX_VALUES]


def _zones(model_path: str | None) -> list[str]:
    if not model_path or not Path(model_path).is_file():
        return []
    try:
        from bsim_mcp.adapter.model import Model
        return [z.id for z in Model.load(Path(model_path)).zones()]
    except Exception:  # noqa: BLE001 - completion must never fail
        return []


def _complete_room_types(value: str, model_path: str | None) -> list[str]:
    """'ThermalZone1=kon' -> 'ThermalZone1=kontor'; 'ThermalZone1=kontor, Th' -> the next zone."""
    head, _, last = value.rpartition(",")
    head = head + ", " if head else ""
    last = last.strip()
    if "=" in last:
        zone, _, typed = last.partition("=")
        return [f"{head}{zone}={t}" for t in G.ROOM_TYPES if t.startswith(typed.strip().lower())]
    done = {part.split("=")[0].strip().lower() for part in value.split(",") if "=" in part}
    zones = [z for z in _zones(model_path) if z.lower() not in done and z.lower().startswith(last.lower())]
    return [f"{head}{z}=" for z in zones]


def _complete_class(value: str) -> list[str]:
    seen = []
    for classes in G.CLASSES.values():
        seen += [c for c in classes if c not in seen]
    return [c for c in seen if c.startswith(value.lower())]


PATH_ARGS = {"model": "model", "a": "model", "b": "model", "korsel": "run", "variation": "variation",
             "mappe": "dir", "path": "model", "run_dir": "run"}


@mcp.completion()
async def complete(ref, argument, context) -> Completion | None:
    if not isinstance(ref, (PromptReference, ResourceTemplateReference)):
        return None
    name, value = argument.name, argument.value or ""
    given = (context.arguments if context and context.arguments else {}) or {}
    if name == "rumtyper":
        values = _complete_room_types(value, given.get("model"))
    elif name == "klasse":
        values = _complete_class(value)
    elif name in PATH_ARGS:
        values = _complete_path(value, PATH_ARGS[name])
    else:
        return None
    return Completion(values=values[:MAX_VALUES], total=len(values), has_more=len(values) > MAX_VALUES)
