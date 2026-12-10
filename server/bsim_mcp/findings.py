"""The fixed format for findings in a model, shared by the 'fejlfind' prompt and the evaluation
(tools/evallib.py parses and scores it). 'felt' has the form of 'ret' in check_model."""

from __future__ import annotations

FORMAT = """Afslut dit svar med alle de fejl og mangler, du har fundet, som JSON mellem <fund> og </fund>:

<fund>
{"fund": [{"zone": "<zone-id eller null>", "felt": "<OBJEKTTYPE/felt>", "problem": "<kort beskrivelse>"}]}
</fund>

- zone: id på den termiske zone (fx ThermalZone246), eller null når fundet gælder hele modellen (vejrfil, periode, CO₂ ude).
- felt: BSim-objekttypen og feltet, der skal rettes, fx HEATING_CTRL/set_point, LIGHTING/general eller SYSTEM/active. Mangler der et system, så skriv systemtypen, fx HEATING.
- Ét fund pr. problem. Tag kun det med, du mener er reelle fejl eller mangler i modellen."""


def task(model: str, room_types: str) -> str:
    """The request to find faults in a model. It names no tools, so the same text works with and
    without the plugin (the evaluation's conditions)."""
    return (f"Gennemgå BSim-modellen {model} og find fejl og mangler i dens input: værdier, der er forkerte, "
            f"urealistiske eller mangler, set i forhold til rumtyperne og branchevejledningerne for indeklima. "
            f"Rumtyper: {room_types}. Ret ikke noget i modellen, og stil ikke spørgsmål undervejs: arbejd "
            f"selvstændigt, til du er færdig.\n\n{FORMAT}")
