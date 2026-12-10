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

from bsim_mcp import findings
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


@mcp.prompt(name="fejlfind", title="Find fejl i en model")
def fejlfind(model: ModelPath,
             rumtyper: Annotated[str, Field(description="Rumtype pr. zone, fx 'ThermalZone1=kontor, "
                                                        "ThermalZone2=klasselokale'")]) -> str:
    """Find fejl og mangler i modellens input, og afslut med en fast liste (zone, felt, problem)."""
    return findings.task(model, rumtyper.strip())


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


# ---- resources -----------------------------------------------------------------------------------

import json  # noqa: E402

from mcp.server.mcpserver.exceptions import ResourceNotFoundError  # noqa: E402
from mcp.server.mcpserver.resources.templates import ResourceSecurity  # noqa: E402

DOCS = Path(__file__).resolve().parents[2] / "docs"
SKIP_DOCS = ("plan-", "progress")


def _doc_reader(f: Path):
    def read() -> str:
        return f.read_text(encoding="utf-8")
    return read


def _register_docs() -> list[str]:
    uris = []
    if not DOCS.is_dir():  # an installed wheel without the repo's docs
        return uris
    for f in sorted(DOCS.glob("*.md")) + sorted((DOCS / "reference").glob("*.md")):
        if f.name.startswith(SKIP_DOCS):
            continue
        rel = f.relative_to(DOCS).with_suffix("").as_posix()
        first = next((ln.lstrip("# ").strip() for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()), rel)
        uri = f"bsim://docs/{rel}"
        mcp.resource(uri, name=f"docs/{rel}", title=first, mime_type="text/markdown",
                     description=f"Pluginnets dokumentation: {first} (docs/{f.relative_to(DOCS).as_posix()})")(_doc_reader(f))
        uris.append(uri)
    return uris


DOC_URIS = _register_docs()


def guidelines_markdown() -> str:
    lines = ["# Grænser fra branchevejledningerne for indeklima", "",
             "Som pluginnet bruger dem i check_model og check_results. Kilder med sidetal i hver tabel.", "",
             "## Rumtyper", "", "| Rumtype | Kategori | Klasser |", "|---|---|---|"]
    lines += [f"| {rt} | {cat} | {', '.join(G.CLASSES[cat])} |" for rt, cat in G.ROOM_TYPES.items()]
    lines += ["", "## Operativ temperatur (nedre–øvre °C)", "",
              "Sommer = maj–sep, overgang = apr og okt, vinter = nov–mar.", "",
              "| Kategori | Klasse | Sommer | Overgang | Vinter |", "|---|---|---|---|---|"]
    fmt = lambda r: f"{r[0]:g}–{r[1]:g}".replace(".", ",")
    for (cat, cls), per in G.TEMPERATURE.items():
        lines.append(f"| {cat} | {cls} | {fmt(per['sommer'])} | {fmt(per['overgang'])} | {fmt(per['vinter'])} |")
    lines += ["", "Kilder: " + "; ".join(f"{c}: {r}" for c, r in G.TEMPERATURE_REF.items()), "",
              "## Tilladte timer i brugstiden over øvre grænse / over øvre grænse + 1 °C", "",
              "| Kategori | apr–okt | nov–mar |", "|---|---|---|"]
    show = lambda v: "ingen grænse" if v is None else f"{v[0]} / {v[1]}"
    for cat, t in G.TOLERANCE.items():
        lines.append(f"| {cat} | {show(t['apr-okt'])} | {show(t['nov-mar'])} |")
    lines += ["", f"Ved brug 7 dage om ugen: apr–okt {show(G.TOLERANCE_7DAYS['apr-okt'])}, "
                  f"nov–mar {show(G.TOLERANCE_7DAYS['nov-mar'])}. Pr. uges sommerferie fratrækkes "
                  f"{G.HOLIDAY_DEDUCTION[0]} / {G.HOLIDAY_DEDUCTION[1]} timer.",
              "Kilder: " + "; ".join(f"{c}: {r}" for c, r in G.TOLERANCE_REF.items())]
    return "\n".join(lines) + "\n"


@mcp.resource("bsim://guidelines", name="guidelines", title="Grænser fra branchevejledningerne",
              mime_type="text/markdown",
              description="Rumtyper, klasser, temperaturgrænser og tilladte timer med kilde og sidetal")
def guidelines_resource() -> str:
    return guidelines_markdown()


@mcp.resource("bsim://variables", name="variables", title="Resultatvariabler", mime_type="application/json",
              description="De resultatvariabler BSim kan skrive (ude, zone, konstruktion, vindue) med enhed")
def variables_resource() -> str:
    from bsim_mcp.adapter import variables as V
    return json.dumps(V.catalogue(), ensure_ascii=False, indent=1)


@mcp.resource("bsim://weather", name="weather", title="Vejrfiler", mime_type="application/json",
              description="Vejrfilerne i BSim-installationens Climate-mappe med station og placering")
def weather_resource() -> str:
    from bsim_mcp import server as S
    return json.dumps(S.list_weather_files(), ensure_ascii=False, indent=1)


def _json_or_missing(d: dict, what: str) -> str:
    if not d.get("ok"):
        raise ResourceNotFoundError(f"{what}: {d.get('error')}")
    return json.dumps(d, ensure_ascii=False, indent=1, default=str)


@mcp.resource("bsim://model/{+path}", name="model", title="BSim-model", mime_type="application/json",
              description="Overblik over en model (som describe_model). path: fuld sti, fx "
                          "bsim://model/C:/Projekter/Kontor.bsimxml",
              security=ResourceSecurity(exempt_params={"path"}))
def model_resource(path: str) -> str:
    p = Path(path)
    if p.suffix.lower() not in MODEL_SUFFIXES or not p.is_file():
        raise ResourceNotFoundError(f"No BSim model at {path}")
    from bsim_mcp import server as S
    return _json_or_missing(S.describe_model(str(p)), str(p))


@mcp.resource("bsim://run/{+run_dir}", name="run", title="Simulering", mime_type="application/json",
              description="Status og nøgletal for en kørsel (som get_simulation_status og summarize_results). "
                          "run_dir: kørselsmappen, fx bsim://run/C:/Projekter/runs/Kontor_20261209-120000",
              security=ResourceSecurity(exempt_params={"run_dir"}))
def run_resource(run_dir: str) -> str:
    d = Path(run_dir)
    if not (d / "run.json").is_file():
        raise ResourceNotFoundError(f"No run folder at {run_dir}")
    from bsim_mcp import server as S
    status = S.get_simulation_status(str(d))
    out = {"status": status}
    if status.get("status") == "OK":
        out["summary"] = S.summarize_results(str(d))
    return json.dumps(out, ensure_ascii=False, indent=1, default=str)
