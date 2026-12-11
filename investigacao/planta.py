#!/usr/bin/env python3
"""
Floor plan of the place of the measurements (not to scale).

Usage:
    python investigacao/planta.py [output folder]
"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle

PAREDE, VIDRO, PORTA, MOVEL = "#333333", "#3b8fd9", "#8a5a2b", "#d9d9d9"
NO = {"S": "#f2a65a", "R": "#7fb2e5", "C": "#8cc98c"}

saida = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent / "resultados")
saida.mkdir(parents=True, exist_ok=True)
fig, ax = plt.subplots(figsize=(6.4, 4.4))

ax.add_patch(Rectangle((0, 0), 605, 404, fill=False, ec=PAREDE, lw=4))
for x, y in [((224, 224), (0, 404)), ((332, 332), (0, 160)), ((332, 605), (160, 160)),
             ((332, 605), (248, 248)), ((332, 332), (248, 404))]:
    ax.plot(x, y, color=PAREDE, lw=3, solid_capstyle="round")
ax.plot((332, 332), (162, 212), color=PORTA, lw=3)
ax.plot((548, 548), (163, 245), color=VIDRO, lw=3)
ax.annotate("porta de vidro", (548, 204), (614, 204), color=VIDRO, fontsize=8, va="center",
            arrowprops={"arrowstyle": "-", "color": VIDRO, "lw": 0.8})

for x, y, nome in [(112, 202, "Outro cômodo"), (468, 92, "Escritório"),
                   (400, 236, "Banheiro"), (468, 386, "Sala")]:
    ax.text(x, y, nome, ha="center", va="center", fontsize=9, style="italic", color="#666666")

for x, y, w, h, nome in [(368, 12, 80, 28, "monitor"), (516, 12, 80, 28, "computador"),
                         (440, 256, 118, 24, "TV"), (430, 292, 78, 30, "notebook")]:
    ax.add_patch(Rectangle((x, y), w, h, fc=MOVEL, ec="#888888", lw=1))
    ax.text(x + w / 2, y + h / 2, nome, ha="center", va="center", fontsize=7.5)

for x, y, nome in [(468, 26, "S1"), (498, 48, "S2"), (545, 134, "R2"), (500, 206, "C"), (534, 308, "R1")]:
    ax.add_patch(Circle((x, y), 14, fc=NO[nome[0]], ec=PAREDE, lw=1.2, zorder=3))
    ax.text(x, y, nome, ha="center", va="center", fontsize=9, weight="bold", zorder=4)

ax.set_xlim(-8, 690)
ax.set_ylim(412, -8)
ax.set_aspect("equal")
ax.axis("off")
fig.tight_layout(pad=0.2)
for ext in ("pdf", "png"):
    fig.savefig(saida / f"planta.{ext}", dpi=200, bbox_inches="tight")
