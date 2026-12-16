"""Optional headless report renderer."""

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import StrMethodFormatter


def render(runs, path, synthetic, window):
    ink, muted, paper = "#132e34", "#48636b", "#f6f5ef"
    colors = {"queue": "#00796b", "cross": "#c84c22"}
    fig = Figure(figsize=(12, 7.2), facecolor=paper)
    FigureCanvasAgg(fig)
    source = "SYNTHETIC   /   SEED 42" if synthetic else "CSV   /   USER INPUT"
    fig.text(0.04, 0.935, "TICKFORGE    /    EXECUTION STUDY", weight="bold", color=ink)
    fig.text(0.96, 0.935, source, ha="right", color=muted, family="monospace")
    fig.text(0.04, 0.844, "One signal, two execution paths", fontsize=26, weight="bold", color=ink)
    queue = runs["queue"]
    policy = queue.policy
    fig.text(
        0.04,
        0.787,
        f"Channel {window}   /   {len(queue.marks):,} snapshots   /   "
        f"CNY {policy.tick_value / 100:g} per tick   /   CNY {policy.fee / 100:g} per lot per side",
        color=muted,
    )
    axes = []
    for y, height, label in [
        (0.39, 0.30, "NET P&L   /   CNY"),
        (0.12, 0.155, "DRAWDOWN   /   CNY"),
    ]:
        ax = fig.add_axes([0.10, y, 0.615, height], facecolor=paper)
        ax.set_title(label, loc="left", fontsize=9, weight="bold", color=ink, pad=10)
        ax.spines[:].set_visible(False)
        ax.tick_params(colors=muted, length=0, pad=7, labelsize=9)
        ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        ax.grid(axis="y", color="#d5ded9", linewidth=0.7)
        ax.margins(x=0)
        axes.append(ax)
    axes[0].tick_params(labelbottom=False)
    axes[1].set_xlabel("Snapshot index", color=muted, fontsize=9)
    for i, (name, run) in enumerate(runs.items()):
        color = colors[name]
        pnl = [m.pnl / 100 for m in run.marks]
        underwater = [-m.drawdown / 100 for m in run.marks]
        axes[0].plot(pnl, color=color, linewidth=1.5)
        axes[1].plot(underwater, color=color, linewidth=1)
        axes[1].fill_between(range(len(pnl)), underwater, color=color, alpha=0.10)
        y = 0.70 - i * 0.305
        title = f"QUEUE   /   WAIT {policy.wait}" if i == 0 else "CROSS   /   NEXT BOOK"
        fig.text(0.76, y, title, weight="bold", color=color)
        fig.text(0.76, y - 0.068, f"{pnl[-1]:+,.2f}", weight="bold", fontsize=21, color=color)
        cancels = sum(e.kind == "cancel_ack" for e in run.events)
        for j, (key, value) in enumerate(
            [
                ("Max DD", f"{-min(underwater):,.2f}"),
                ("Cancels", cancels),
                ("End lots", run.position),
            ]
        ):
            fig.text(0.76, y - 0.115 - j * 0.04, key, color=muted)
            fig.text(
                0.96, y - 0.115 - j * 0.04, str(value), ha="right", family="monospace", color=ink
            )
    fig.text(0.96, 0.037, "PAPER ONLY   /   MARKED TO EXIT", ha="right", color=muted, fontsize=8)
    fig.savefig(path, dpi=140)
