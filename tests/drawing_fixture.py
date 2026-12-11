"""A two-page vector PDF floor plan for the tests, drawn with matplotlib (TrueType text, so the
text layer can be read). Page 1: two offices with room labels and areas and the scale 1:100.
Page 2: an empty page with no text."""

from __future__ import annotations

from pathlib import Path


def make_pdf(path: Path) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.patches import Rectangle

    matplotlib.rcParams["pdf.fonttype"] = 42
    with PdfPages(path) as pdf:
        fig = plt.figure(figsize=(11.69, 8.27))  # A4 landscape
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, 297)
        ax.set_ylim(0, 210)
        ax.axis("off")
        ax.add_patch(Rectangle((40, 60), 50, 40, fill=False, lw=2))
        ax.add_patch(Rectangle((90, 60), 30, 40, fill=False, lw=2))
        ax.text(65, 85, "Kontor", ha="center", fontsize=10)
        ax.text(65, 80, "1.01", ha="center", fontsize=10)
        ax.text(65, 74, "20,0 m²", ha="center", fontsize=10)
        ax.text(105, 80, "Mødelokale 1.02  12,0 m2", ha="center", fontsize=7)
        ax.text(200, 20, "Plan stueetage   M 1:100", fontsize=12)
        pdf.savefig(fig)
        plt.close(fig)
        fig = plt.figure(figsize=(8.27, 11.69))
        pdf.savefig(fig)
        plt.close(fig)
    return path
