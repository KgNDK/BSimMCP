"""A Word report (.docx) of one simulation: the model, its check against the guidelines, the
results with charts and, optionally, a parameter variation's spread and sensitivity.

Built only from the plugin's own tools (describe_model, describe_schedules, check_model,
summarize_results, results_series, check_results, variation_results), so the report says the
same as the tools do. Charts are drawn with matplotlib and embedded as PNG."""

from __future__ import annotations

import io
import json
from datetime import date
from pathlib import Path

GUIDE = "Branchevejledning for indeklima"
STATUS = {"ok": "OK", "advarsel": "Advarsel", "fejl": "Fejl", "info": "Info", "ikke vurderet": "Ikke vurderet",
          "overholdt": "Overholdt", "ikke overholdt": "Ikke overholdt"}


class ReportError(ValueError):
    pass


def _num(v, d=1):
    if isinstance(v, bool):
        return "ja" if v else "nej"
    if isinstance(v, float) and v.is_integer() and abs(v) >= 10:
        v = int(v)
    if isinstance(v, (int, float)):
        s = f"{v:,.{d}f}" if isinstance(v, float) else f"{v:,d}"
        return s.replace(",", " ").replace(".", ",")
    if isinstance(v, (list, tuple)):
        return " / ".join(_num(x, d) for x in v)  # a comma is the decimal sign
    return "" if v is None else str(v)


EVAL = {"hours_above": "Timer over {v} °C", "hours_below": "Timer under {v} °C", "max": "Maks.", "min": "Min.",
        "mean": "Middel", "sum": "Sum"}


def _metric(name: str) -> str:
    """'hours_above_26__Top(ThermalZone151)°C' -> 'Timer over 26 °C: Top, ThermalZone151'."""
    import re
    m = re.match(r"(hours_above|hours_below|max|min|mean|sum)(?:_([\d.]+))?__(\w+)\(([^)]*)\)(.*)", name)
    if not m:
        return name
    ev, val, var, obj, unit = m.groups()
    label = EVAL[ev].format(v=val)
    return f"{label}: {var} {obj}" + (f" [{unit}]" if unit and not ev.startswith("hours") else "")


class _Doc:
    def __init__(self, title: str):
        from docx import Document
        from docx.shared import Pt
        self.d = Document()
        st = self.d.styles["Normal"]
        st.font.name, st.font.size = "Calibri", Pt(10.5)
        self.d.core_properties.title = title
        self.d.add_heading(title, 0)
        self.figures = 0

    def h(self, text, level=1):
        self.d.add_heading(text, level)

    def p(self, text, italic=False, bold=False):
        par = self.d.add_paragraph()
        r = par.add_run(text)
        r.italic, r.bold = italic, bold
        return par

    def bullets(self, items):
        for t in items:
            self.d.add_paragraph(str(t), style="List Bullet")

    def table(self, header, rows, widths=None):
        from docx.shared import Cm, Pt
        if not rows:
            return
        t = self.d.add_table(rows=1, cols=len(header))
        t.style = "Light Grid Accent 1"
        for c, h in zip(t.rows[0].cells, header):
            c.text = str(h)
        for row in rows:
            cells = t.add_row().cells
            for c, v in zip(cells, row):
                c.text = _num(v)
        for r in t.rows:
            for c in r.cells:
                for par in c.paragraphs:
                    for run in par.runs:
                        run.font.size = Pt(9)
        if widths:
            for r in t.rows:
                for c, w in zip(r.cells, widths):
                    c.width = Cm(w)
        self.d.add_paragraph()

    def figure(self, fig, caption):
        from docx.shared import Cm
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
        buf.seek(0)
        self.d.add_picture(buf, width=Cm(15.5))
        self.figures += 1
        self.p(f"Figur {self.figures}. {caption}", italic=True)

    def save(self, path: Path):
        self.d.save(str(path))


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    return plt


MONTHS = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]


def _month_chart(series: list[dict]):
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7, 3))
    bars = [(f"{s['variable']} {z}", v["kWh"]) for s in series for z, v in s["objects"].items() if any(v["kWh"])]
    if not bars:
        plt.close(fig)
        return None
    w = 0.8 / len(bars)
    for i, (name, ys) in enumerate(bars):
        ax.bar([m + (i - (len(bars) - 1) / 2) * w for m in range(12)], ys, w, label=name)
    ax.set_xticks(range(12), MONTHS)
    ax.set_ylabel("kWh pr. måned")
    ax.legend(frameon=False, fontsize=8)
    return fig


def _duration_chart(dur: dict, limits=(26, 27)):
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7, 3))
    for z, v in dur["objects"].items():
        ax.plot(dur["x_hours"], v["values"], label=z)
    for i, t in enumerate(limits):
        ax.axhline(t, color="grey", lw=0.8, ls="--")
        ax.text(dur["x_hours"][-1], t, f"{t} °C", ha="right", va="top" if i == 0 else "bottom", fontsize=7,
                color="grey", bbox={"fc": "white", "ec": "none", "pad": 0.5})
    ax.set_xlabel("Timer i året")
    ax.set_ylabel(f"{dur['variable']} [{dur['unit']}]")
    ax.legend(frameon=False, fontsize=8)
    return fig


def build(run_dir: str, room_types: dict[str, str] | None = None, klasse: str = "standard",
          variation_dir: str | None = None, title: str | None = None, output_path: str | None = None) -> dict:
    from bsim_mcp import server as S

    rd = Path(run_dir).expanduser().resolve()
    try:
        run = json.loads((rd / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ReportError(f"{rd} is not a finished run folder (no run.json); give a run_dir from run_simulation")
    if not run.get("ok"):
        raise ReportError(f"The run did not finish ({run.get('status')}: {run.get('message')})")
    model_path = run.get("source_model") or run["model"]
    if not Path(model_path).is_file():
        model_path = run["model"]

    def need(d, what):
        if not d.get("ok"):
            raise ReportError(f"{what}: {d.get('error')}")
        return d

    desc = need(S.describe_model(model_path), "describe_model")
    summ = need(S.summarize_results(str(rd)), "summarize_results")
    sched = S.describe_schedules(model_path)
    mcheck = S.check_model(model_path, room_types, klasse) if room_types else None
    rcheck = S.check_results(str(rd), room_types, klasse) if room_types else None
    for d, what in ((mcheck, "check_model"), (rcheck, "check_results")):
        if d is not None:
            need(d, what)
    var = need(S.variation_results(variation_dir, name="rapport"), "variation_results") if variation_dir else None

    name = Path(model_path).stem
    doc = _Doc(title or f"BSim-simulering: {name}")
    doc.p(f"Model: {model_path}\nKørsel: {rd.name}\nDato: {date.today():%d.%m.%Y}. "
          f"Rapporten er lavet automatisk med bsim-plugin ud fra BSimCLI's resultater.", italic=True)

    # ---- 1 model
    doc.h("Model og forudsætninger")
    sim = desc["simulation"]
    loc = desc.get("location") or {}
    doc.table(["Emne", "Værdi"], [
        ["Periode", sim["period"]],
        ["Tidsskridt pr. time", _num(sim["time_steps_per_hour"], 0)],
        ["Vejrfil", Path(desc.get("weather_file") or "").name or "(ingen)"],
        ["Placering", f"{loc.get('id', '')}, {_num(loc.get('latitude'), 2)}° N, {_num(loc.get('longitude'), 2)}° Ø" if loc else "(ingen)"],
        ["Database", Path(desc.get("database") or "").name],
        ["Zoner i alt", f"{desc['totals']['zones']} zoner, {_num(desc['totals']['floor_area_m2'])} m², "
                        f"{_num(desc['totals']['net_volume_m3'])} m³"],
    ], widths=[4, 12])
    doc.h("Zoner", 2)
    doc.table(["Zone", "Rumtype", "Areal m²", "Volumen m³", "Aktive systemer"],
              [[z["id"], (room_types or {}).get(z["id"], ""), z["floor_area_m2"], z["net_volume_m3"],
                ", ".join(z["active_systems"]) or "ingen"] for z in desc["zones"]])
    doc.h("Konstruktioner", 2)
    doc.table(["Type", "Placering", "Antal", "Areal m²", "U W/m²K"],
              [[c["type"], c["boundary"], c["count"], c["area_m2"], " / ".join(_num(u, 3) for u in c["u_values"])]
               for c in desc.get("constructions", [])])
    if sched.get("ok") and sched.get("systems"):
        doc.h("Systemer og driftstider", 2)
        rows = []
        for s in sched["systems"]:
            when = "; ".join(f"{x['n']}: {x['when']}" for x in s.get("schedules", [])) or "ingen skemaer"
            rows.append([s["zone"], s["system"].split(" ", 2)[-1], s["type"], "ja" if s["active"] else "nej",
                         s.get("hours_on", ""), when])
        doc.table(["Zone", "System", "Type", "Aktiv", "Timer/år", "Skemaer (første der passer, gælder)"], rows,
                  widths=[2.4, 2.4, 1.8, 1.0, 1.4, 7.5])

    # ---- 2 model check
    if mcheck:
        doc.h("Tjek af modellen")
        doc.p(f"Modellens input er sammenholdt med {GUIDE} (klasse: {klasse}).")
        setup = mcheck.get("opsætning", [])
        if setup:
            doc.table(["Status", "Tjek", "Fund"], [[STATUS.get(f["status"], f["status"]), f["tjek"], f["fund"]]
                                                 for f in setup], widths=[2, 2.5, 11.5])
        for z in mcheck.get("zoner", []):
            doc.h(f"{z['zone']} ({z['rumtype']}, {_num(z['areal_m2'])} m²)", 2)
            k = z.get("nøgletal", {})
            doc.p("; ".join(f"{a.replace('_', ' ')}: {_num(v)}" for a, v in k.items()))
            fund = z.get("fund", [])
            if fund:
                doc.table(["Status", "Tjek", "Fund"], [[STATUS.get(f["status"], f["status"]), f["tjek"], f["fund"]]
                                                     for f in fund], widths=[2, 2.5, 11.5])
            else:
                doc.p("Ingen fund.")

    # ---- 3 results
    doc.h("Resultater")
    per = summ["period"]
    doc.p(f"Periode i resultatfilen: {per['first']} til {per['last']} ({_num(per['hours'])} timer).")
    rows = []
    for obj, vs in summ["objects"].items():
        if obj.startswith("["):
            continue
        t = vs.get("Top") or vs.get("TopMean") or {}
        ha = t.get("hours_above", {})
        rows.append([obj, t.get("min", ""), t.get("mean", ""), t.get("max", ""), ha.get("26", ""), ha.get("27", ""),
                     vs.get("qHeating", {}).get("sum_kWh", ""), vs.get("qCooling", {}).get("sum_kWh", ""),
                     (vs.get("Co2") or {}).get("max", "")])
    doc.table(["Zone", "Top min °C", "Top middel °C", "Top max °C", "Timer > 26 °C", "Timer > 27 °C",
               "Varme kWh", "Køling kWh", "CO₂ max ppm"], rows)
    doc.p("Timerne over 26 og 27 °C er her talt over alle timer. Vurderingen mod vejledningen nedenfor "
          "tæller kun brugstiden.", italic=True)
    heat = [S.results_series(str(rd), v, aggregate="month") for v in ("qHeating", "qCooling")]
    fig = _month_chart([s for s in heat if s.get("ok")])
    if fig is not None:
        doc.figure(fig, "Varme- og køleforbrug pr. måned.")
    dur = S.results_series(str(rd), "Top", aggregate="duration", thresholds_c=[26, 27])
    if dur.get("ok"):
        doc.figure(_duration_chart(dur), "Varighedskurve for den operative temperatur (alle timer).")

    # ---- 4 guideline assessment
    if rcheck:
        doc.h("Vurdering mod branchevejledningen")
        for z in rcheck.get("zoner", []):
            doc.h(f"{z['zone']} ({z['rumtype']}): {STATUS.get(z['status'], z['status'])}", 2)
            lim = z.get("øvre_grænser_C", {})
            if lim:
                doc.p("Øvre grænser: " + ", ".join(f"{k} {_num(v)} °C" for k, v in lim.items()) +
                      f" ({z.get('variabel', 'Top')}).")
            doc.table(["Periode", "Timer i brug", "Over grænse", "Over grænse + 1 °C", "Status"],
                      [[k, v.get("timer_i_brug", ""), v.get("over_grænse", ""), v.get("over_grænse_plus_1", ""),
                        STATUS.get(v.get("status"), v.get("status", ""))] for k, v in z.get("perioder", {}).items()])
            extra = [f"{k}: {v['fund']}" for k, v in z.items() if isinstance(v, dict) and "fund" in v]
            doc.bullets(extra + list(z.get("noter", [])))
            if z.get("kilde"):
                doc.p(f"Kilde: {z['kilde']}", italic=True)

    # ---- 5 variation
    if var:
        doc.h("Parametervariation")
        doc.p(f"{var['ok_models']} af {var['rows']} modeller er simuleret"
              + (f" (mangler: {', '.join(var['missing'][:10])})" if var.get("missing") else "")
              + f". Tid: {var['time']}. Fuld tabel: {Path(var['xlsx']).name}.")
        doc.table(["Nøgletal", "Basis", "Min", "Median", "Maks", "Vigtigste parametre (Spearman ρ)"],
                  [[_metric(s["nøgletal"]), s.get("basis", ""), s["min"], s["median"], s["maks"],
                    ", ".join(f"{x['parameter']} {_num(x['rho'], 2)}" for x in s.get("sensitivitet", [])[:3])]
                   for s in var["summary"]], widths=[4.5, 1.6, 1.6, 1.6, 1.6, 5.1])
        doc.p("ρ nær ±1 betyder, at nøgletallet følger parameteren tæt; nær 0, at den næsten ingen betydning "
              "har inden for de valgte grænser.", italic=True)

    if not room_types:
        doc.p("Rumtyper blev ikke angivet, så modellen og resultaterne er ikke vurderet mod "
              "branchevejledningen.", italic=True)
    notes = list(run.get("notes", []))
    if notes:
        doc.h("Noter fra kørslen", 2)
        doc.bullets(notes)

    if output_path:
        out = Path(output_path).expanduser()
        if out.is_dir():
            out = out / f"{name}_rapport.docx"
    else:
        out = rd / f"{name}_rapport.docx"
    if out.resolve() == Path(model_path).resolve():
        raise ReportError("output_path is the model itself")
    doc.save(out)
    return {"ok": True, "report": str(out), "sections": [p.text for p in doc.d.paragraphs
                                                          if p.style.name.startswith("Heading 1")]}
