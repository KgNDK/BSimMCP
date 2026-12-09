"""Output schemas (MCP structuredContent) for the most used tools.

Each schema names the fields the tool always or often returns; additionalProperties is allowed, so
a field that is not described here is passed on unchanged and never lost. Fields are only required
when the tool always returns them on success (a failure is a tool error and is not validated).
TypedDict, not BaseModel: a model would add missing optional fields as null.

No `from __future__ import annotations` here: pydantic reads these annotations at runtime."""

from typing import Annotated, Any

from pydantic import ConfigDict, Field, with_config
from typing_extensions import NotRequired, TypedDict

OPEN = ConfigDict(extra="allow")


@with_config(OPEN)
class BsimInfo(TypedDict):
    ok: bool
    cli_path: Annotated[str, Field(description="BSimCLI.exe in use (from BSIM_CLI_PATH)")]
    bsim_version: str


@with_config(OPEN)
class Room(TypedDict):
    id: str
    rid: str
    floor_area_m2: float
    net_volume_m3: float


@with_config(OPEN)
class Zone(TypedDict):
    id: str
    rid: str
    floor_area_m2: float
    net_volume_m3: float
    rooms: NotRequired[list[Room]]


@with_config(OPEN)
class ListZones(TypedDict):
    ok: bool
    zones: list[Zone]


@with_config(OPEN)
class SimulationStatus(TypedDict):
    ok: bool
    status: NotRequired[Annotated[str, Field(
        description="RUNNING, OK, CANCELLED or a failure such as FAILED, TIMEOUT, NAN_RESULTS")]]
    message: NotRequired[str]
    run_dir: NotRequired[str]
    seconds: NotRequired[float]
    exit_code: NotRequired[int | None]
    results: NotRequired[Annotated[str, Field(description="The _res.txt result file")]]
    model: NotRequired[str]
    source_model: NotRequired[str]
    log: NotRequired[str]
    next: NotRequired[str]
    error: NotRequired[str]


@with_config(OPEN)
class Period(TypedDict):
    first: str
    last: str
    hours: int


@with_config(OPEN)
class SummarizeResults(TypedDict):
    ok: bool
    period: Period
    objects: Annotated[dict[str, dict[str, Any]], Field(
        description="Per zone/object: per variable unit, min, max, mean and sum_kWh or hours_above")]
    results: str
    variables: list[str]
    other_objects: NotRequired[list[str]]


@with_config(OPEN)
class VariationStatus(TypedDict):
    ok: bool
    running: bool
    models: int
    counts: Annotated[dict[str, int], Field(description="Number of models per status")]
    eta_minutes: NotRequired[float]
    seconds_per_model: NotRequired[float]
    failed: NotRequired[list[dict[str, Any]]]
    failed_more: NotRequired[int]
    job: NotRequired[dict[str, Any]]


@with_config(OPEN)
class SearchStatus(TypedDict):
    ok: bool
    dir: str
    state: Annotated[str, Field(description="created, running, done, cancelled or error")]
    rounds: int
    simulations: int
    xpaths: NotRequired[list[str]]
    range: NotRequired[list[float]]
    tested: NotRequired[list[dict[str, Any]]]
    result: NotRequired[dict[str, Any]]


@with_config(OPEN)
class RunItem(TypedDict):
    kind: Annotated[str, Field(description="run, variation or search")]
    path: str
    size_mb: float
    status: NotRequired[str]
    age_days: NotRequired[float]
    raw_mb: NotRequired[float]
    busy: NotRequired[str]


@with_config(OPEN)
class ListRuns(TypedDict):
    ok: bool
    folder: str
    count: int
    total_mb: float
    items: list[RunItem]
