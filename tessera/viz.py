"""Shared matplotlib styling for static reports (palette validated for the dark surface)."""
SURFACE = "#0b1020"
TEXT = "#e6edf7"
MUTED = "#8b98b0"
GRID = "#1c2438"
# categorical slots, in fixed order: cyan, magenta, amber, violet
COLORS = ["#0aa3c2", "#e8488f", "#c98a12", "#8f7df5"]


def style():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "text.color": TEXT,
        "xtick.color": MUTED, "ytick.color": MUTED, "axes.grid": True, "grid.color": GRID,
        "grid.linewidth": 0.8, "axes.spines.top": False, "axes.spines.right": False,
        "axes.titleweight": "bold", "axes.titlesize": 11, "font.family": "monospace",
        "legend.labelcolor": TEXT,
    })
    return plt
