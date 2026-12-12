"""Build the report's figures from docs/visualizations/data/figures.json.

Usage (from the repo root):  python docs/report/make_figures.py
Writes docs/report/figures/*.pdf. All values come from committed aggregate outputs.
"""
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "report" / "figures"
OUT.mkdir(parents=True, exist_ok=True)
D = json.loads((ROOT / "docs/visualizations/data/figures.json").read_text())

BLUE, ORANGE = "#257de0", "#f47230"  # validated categorical slots 1-2
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update({
    "font.size": 8, "axes.titlesize": 8.5, "axes.labelsize": 8,
    "xtick.labelsize": 7, "ytick.labelsize": 7,
    "axes.edgecolor": INK2, "axes.labelcolor": INK, "text.color": INK,
    "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.6,
    "lines.linewidth": 1.6, "lines.markersize": 4,
    "pdf.fonttype": 42, "font.family": "DejaVu Sans",
})

COHORTS = [r["cohort"] for r in D["e0"]["monthly_cohorts"]]
X = list(range(len(COHORTS)))
MON = ["O", "N", "D", "J", "F", "M", "A", "M", "J", "J*"]
XLAB = [f"{m}\n'{c[2:4]}" if i in (0, 3) else m for i, (m, c) in enumerate(zip(MON, COHORTS))]


def by_cohort(rows, key="cohort"):
    return {r[key]: r for r in rows}


def style_x(ax):
    ax.set_xticks(X)
    ax.set_xticklabels(XLAB)
    ax.set_xlim(-0.4, len(X) - 0.6)


def end_label(ax, y, text, color, dy=0):
    ax.annotate(text, (X[-1], y), xytext=(4, dy), textcoords="offset points",
                va="center", fontsize=7, color=INK)
    ax.plot([], [], color=color)


def wilson(k, n, z=1.96):
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return c - h, c + h


# ---------- Figure 1: structure (E3) ----------
summ = by_cohort(D["e3"]["cohort_summary"])
conc = by_cohort(D["e3"]["concentration"])
prev = {}
for r in D["e3"]["feature_prevalence"]:
    prev[(r["cohort"], r["metric"])] = r["share"]

fig, axs = plt.subplots(1, 3, figsize=(6.5, 2.05), constrained_layout=True)

ax = axs[0]
ax.plot(X, [summ[c]["body_chars_median"] / 1000 for c in COHORTS], color=BLUE, marker="o")
ax.set_title("(a) Median body size (k chars)", loc="left")
ax.set_ylim(0, 9)
style_x(ax)

ax = axs[1]
tab = [100 * prev[(c, "has_table")] for c in COHORTS]
code = [100 * prev[(c, "has_code_block")] for c in COHORTS]
ax.plot(X, code, color=BLUE, marker="o", label="code block")
ax.plot(X, tab, color=ORANGE, marker="s", label="table")
ax.text(0.2, code[0] - 9, "code block", color=INK, fontsize=7)
ax.text(0.2, tab[0] + 5, "table", color=INK, fontsize=7)
ax.set_title("(b) Skills with feature (%)", loc="left")
ax.set_ylim(0, 100)
style_x(ax)

ax = axs[2]
effn = [conc[c]["effective_template_count"] / conc[c]["n_skills"] for c in COHORTS]
ax.plot(X, effn, color=BLUE, marker="o")
ax.annotate("Feb spike", (4, effn[4]), xytext=(8, 2), textcoords="offset points",
            fontsize=7, color=INK)
ax.set_title("(c) Eff. templates ÷ cohort size", loc="left")
ax.set_ylim(0, 1)
style_x(ax)

fig.savefig(OUT / "fig_structure.pdf")
plt.close(fig)

# ---------- Figure 2: phrasing, semantics, authorship ----------
style = by_cohort(D["e4"]["style"])
within = {r["cohort_a"]: r for r in D["e5"]["pairwise_distance"] if r["relation"] == "within_cohort"}
e5c = by_cohort(D["e5"]["cohort_concentration"])
e2 = {r["cohort"]: r for r in D["e2"]["cohort_shares"] if r["dimension"] == "cohort"}

fig, axs = plt.subplots(1, 3, figsize=(6.5, 2.05), constrained_layout=True)

ax = axs[0]
imp = [100 * style[c]["body_imperative_share"] for c in COHORTS]
you = [100 * style[c]["body_second_person_share"] for c in COHORTS]
ax.plot(X, imp, color=BLUE, marker="o")
ax.plot(X, you, color=ORANGE, marker="s")
ax.text(1.0, 66, "imperative", fontsize=7)
ax.text(5.2, you[5] - 13, "“you”", fontsize=7)
ax.set_title("(a) English bodies w/ cue (%)", loc="left")
ax.set_ylim(0, 100)
style_x(ax)

ax = axs[1]
ax.plot(X, [e5c[c]["normalized_entropy"] for c in COHORTS], color=BLUE, marker="o")
ax.plot(X, [within[c]["mean"] for c in COHORTS], color=ORANGE, marker="s")
ax.text(0.1, 0.955, "cluster entropy (norm.)", fontsize=7)
ax.text(0.1, 0.52, "mean cosine distance", fontsize=7)
ax.set_title("(b) Semantic diversity (E5)", loc="left")
ax.set_ylim(0.4, 1.0)
style_x(ax)

ax = axs[2]
sh, lo, hi = [], [], []
for c in COHORTS:
    k, n = e2[c]["creation_positive"], e2[c]["n_history"]
    a, b = wilson(k, n)
    sh.append(100 * k / n)
    lo.append(100 * (k / n - a))
    hi.append(100 * (b - k / n))
ax.errorbar(X, sh, yerr=[lo, hi], color=BLUE, marker="o", capsize=2, elinewidth=0.8)
ax.axhline(100 * D["e2"]["final_range"][0]["share_history"], color=INK2, lw=0.8, ls="--")
ax.text(4.6, 33.4, "overall 32.5%", fontsize=7, color=INK2)
ax.set_title("(c) Agent marker, creation (%)", loc="left")
ax.set_ylim(20, 50)
style_x(ax)

fig.savefig(OUT / "fig_trends.pdf")
plt.close(fig)
print("wrote", sorted(p.name for p in OUT.glob("*.pdf")))
