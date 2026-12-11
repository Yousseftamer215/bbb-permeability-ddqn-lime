"""
================================================================================
 STEP 6 - RESULTS FIGURES
================================================================================
 Project : Blood-Brain Barrier (BBB) Permeability Enhancement for CNS Drug
           Design Using DDQN and LIME

 Renders every figure used in the report and the presentation into
 results/figures/.  Run AFTER train.py and lime_explain.py.

 Figures
   fig1_dataset_overview.png        B3DB composition and descriptor space
   fig2_learning_curves.png         DDQN vs DQN vs Tabular-Q (mean +- sd, 3 seeds)
   fig3_convergence.png             TD-loss and Q-value stability / overestimation
   fig4_heldout_performance.png     return, delivery, damage, safety violations
   fig5_policy_adaptation.png       personalisation of the protocol per molecule
   fig6_trajectories.png            example treatment sessions
   fig7_lime_global.png             global LIME feature importance
   fig8_lime_cases.png              local LIME explanations for four drugs
================================================================================
"""

from __future__ import annotations

import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = os.path.join(ROOT, "results")
FIGDIR = os.path.join(RESULTS, "figures")
os.makedirs(FIGDIR, exist_ok=True)

# --------------------------------------------------------------------------- #
# Validated categorical palette (light surface).  Colour is assigned to an
# AGENT, in fixed slot order, and never cycled or reassigned between figures.
# --------------------------------------------------------------------------- #
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
INK_MUTED = "#8a8982"
GRID = "#e4e3df"

AGENT_COLOR = {
    "DDQN":       "#2a78d6",   # slot 1 blue   - the proposed model
    "DQN":        "#eb6834",   # slot 2 orange
    "Tabular-Q":  "#1baf7a",   # slot 3 aqua
    "Rule-based": "#eda100",   # slot 4 yellow
    "Random":     "#e87ba4",   # slot 5 magenta
}
AGENT_ORDER = ["DDQN", "DQN", "Tabular-Q", "Rule-based", "Random"]

SEQ = ["#cfe0f5", "#89b4e8", "#2a78d6", "#1b4f8e"]   # single-hue sequential

plt.rcParams.update({
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID,
    "axes.labelcolor": INK_2,
    "axes.titlecolor": INK,
    "text.color": INK,
    "xtick.color": INK_2,
    "ytick.color": INK_2,
    "grid.color": GRID,
    "font.size": 10,
    "axes.titlesize": 11.5,
    "axes.titleweight": "bold",
    "legend.frameon": False,
    "figure.dpi": 150,
})


def style(ax, ylabel=None, xlabel=None, title=None, grid_axis="y"):
    """Recessive grid + axes; only the spines that carry meaning are kept."""
    ax.grid(True, axis=grid_axis, linewidth=0.7, alpha=0.9, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if ylabel:
        ax.set_ylabel(ylabel)
    if xlabel:
        ax.set_xlabel(xlabel)
    if title:
        ax.set_title(title, loc="left", pad=10)


def save(fig, name):
    path = os.path.join(FIGDIR, name)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    print(f"   saved {name}")


def bar_labels(ax, bars, fmt="{:.2f}", dy=0.012):
    """Direct value labels in text ink - never the series colour."""
    span = ax.get_ylim()[1] - ax.get_ylim()[0]
    for b in bars:
        h = b.get_height()
        ax.text(b.get_x() + b.get_width() / 2, h + dy * span, fmt.format(h),
                ha="center", va="bottom", fontsize=9, color=INK_2)


# =========================================================================== #
# Figure 1 - dataset overview
# =========================================================================== #
def fig1_dataset():
    df = pd.read_csv(os.path.join(ROOT, "data", "processed", "bbb_candidates.csv"))
    fig, axes = plt.subplots(1, 4, figsize=(15, 3.6))

    # (a) class balance
    counts = [int((df.bbb_label == 1).sum()), int((df.bbb_label == 0).sum())]
    b = axes[0].bar(["BBB+", "BBB-"], counts,
                    color=[SEQ[2], SEQ[1]], width=0.55, zorder=3)
    style(axes[0], "compounds", title="a  B3DB class balance")
    bar_labels(axes[0], b, "{:.0f}")
    axes[0].set_ylim(0, max(counts) * 1.18)

    # (b) molecular weight by class
    for lbl, name, col in [(1, "BBB+", SEQ[2]), (0, "BBB-", SEQ[1])]:
        axes[1].hist(df.loc[df.bbb_label == lbl, "MolWt"], bins=40, alpha=0.75,
                     label=name, color=col, zorder=3)
    style(axes[1], "compounds", "molecular weight (Da)",
          "b  Molecular weight")
    axes[1].legend(fontsize=9)

    # (c) the classic TPSA / logP CNS window
    sc = axes[2].scatter(df.MolLogP, df.TPSA, c=df.passive_permeability,
                         cmap="Blues", s=5, alpha=0.6, vmin=0, vmax=1, zorder=3)
    axes[2].axhline(90, color=INK_MUTED, lw=1.2, ls="--", zorder=4)
    axes[2].text(9.5, 95, "TPSA 90", fontsize=8, color=INK_2, ha="right")
    style(axes[2], "TPSA (A$^2$)", "cLogP", "c  CNS chemical space", grid_axis="both")
    axes[2].set_xlim(-6, 10)
    axes[2].set_ylim(0, 250)
    cb = fig.colorbar(sc, ax=axes[2], pad=0.02)
    cb.set_label("passive permeability", fontsize=8)
    cb.ax.tick_params(labelsize=8)

    # (d) why the RL pool is restricted to measured compounds.
    #     Compounds with a curated logBB give a continuous difficulty signal;
    #     the rest can only be imputed with a class mean, which collapses them
    #     onto two spikes.  Training on those would make any "the policy adapts
    #     to difficulty" result an artefact of two clusters.
    meas = df[df.has_measured_logBB == 1].passive_permeability
    imp = df[df.has_measured_logBB == 0].passive_permeability
    axes[3].hist(meas, bins=40, color=SEQ[2], zorder=3,
                 label=f"measured logBB (n={len(meas):,})")
    axes[3].hist(imp, bins=40, color="#8a8982", zorder=4,
                 label=f"binary label, imputed (n={len(imp):,})")
    axes[3].set_yscale("log")
    axes[3].set_ylim(top=3e5)
    axes[3].legend(fontsize=7.5, loc="upper left")
    style(axes[3], "compounds (log scale)", "passive permeability",
          "d  Why the RL pool is restricted")

    fig.suptitle("Figure 1  |  B3DB candidate pool  "
                 f"({len(df):,} compounds, 8 RDKit descriptors)",
                 x=0.005, ha="left", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    save(fig, "fig1_dataset_overview.png")


# =========================================================================== #
# Figure 2 - learning curves
# =========================================================================== #
def fig2_learning():
    curves = pd.read_csv(os.path.join(RESULTS, "training_curves.csv"))
    ev = pd.read_csv(os.path.join(RESULTS, "evaluation.csv"))
    fig, ax = plt.subplots(figsize=(9, 5))

    window = 50
    for agent in ["DDQN", "DQN", "Tabular-Q"]:
        sub = curves[curves.agent == agent]
        pivot = sub.pivot(index="episode", columns="seed", values="return")
        smooth = pivot.rolling(window, min_periods=1).mean()
        mean, sd = smooth.mean(axis=1), smooth.std(axis=1)
        ax.fill_between(mean.index, mean - sd, mean + sd,
                        color=AGENT_COLOR[agent], alpha=0.16, lw=0, zorder=2)
        ax.plot(mean.index, mean, color=AGENT_COLOR[agent], lw=2,
                label=agent, zorder=3)
        ax.text(mean.index[-1] + 25, mean.iloc[-1], agent, fontsize=9.5,
                color=AGENT_COLOR[agent], va="center", fontweight="bold")

    for agent, ls in [("Rule-based", "--"), ("Random", ":")]:
        val = ev[ev.agent == agent]["return"].mean()
        ax.axhline(val, color=AGENT_COLOR[agent], lw=1.6, ls=ls,
                   label=f"{agent} (fixed)", zorder=2)
        ax.text(ax.get_xlim()[1] * 0.02, val + 0.25, agent,
                fontsize=9, color=AGENT_COLOR[agent])

    style(ax, "episode return (50-episode moving average)", "training episode",
          "Figure 2  |  Learning curves - mean +- 1 sd over 3 seeds")
    ax.legend(loc="lower right", fontsize=9, ncol=2)
    ax.set_xlim(0, curves.episode.max() * 1.07)
    fig.tight_layout()
    save(fig, "fig2_learning_curves.png")


# =========================================================================== #
# Figure 3 - convergence & stability diagnostics
# =========================================================================== #
def fig3_convergence():
    diag = pd.read_csv(os.path.join(RESULTS, "diagnostics.csv"))
    curves = pd.read_csv(os.path.join(RESULTS, "training_curves.csv"))
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))

    # (a) TD loss
    for agent in ["DDQN", "DQN"]:
        sub = diag[diag.agent == agent]
        p = sub.pivot_table(index="update", columns="seed", values="td_loss")
        m = p.rolling(40, min_periods=1).mean().mean(axis=1)
        axes[0].plot(m.index, m, color=AGENT_COLOR[agent], lw=1.8, label=agent)
    axes[0].set_yscale("log")
    style(axes[0], "TD loss (log scale)", "gradient update",
          "a  Temporal-difference loss")
    axes[0].legend(fontsize=9)

    # (b) value calibration: V(s0) the agent PREDICTS vs the return it gets.
    #     Both refer to the same whole-episode quantity, so the gap between
    #     them is the estimation bias.
    ev = pd.read_csv(os.path.join(RESULTS, "evaluation.csv"))
    deep = ["DDQN", "DQN"]
    x = np.arange(len(deep))
    pred = [ev[ev.agent == a]["predicted_value"].mean() for a in deep]
    real = [ev[ev.agent == a]["return"].mean() for a in deep]

    b1 = axes[1].bar(x - 0.19, pred, width=0.36, zorder=3,
                     color=[AGENT_COLOR[a] for a in deep],
                     label="predicted V(s$_0$)")
    b2 = axes[1].bar(x + 0.19, real, width=0.36, zorder=3,
                     color=[AGENT_COLOR[a] for a in deep], alpha=0.42,
                     label="realised return")
    for i, a in enumerate(deep):
        bias = pred[i] - real[i]
        axes[1].text(i, max(pred[i], real[i]) * 1.03,
                     f"{'+' if bias >= 0 else '−'}{abs(bias):.2f}",
                     ha="center", fontsize=10, fontweight="bold", color=INK_2)
    for b in list(b1):
        axes[1].text(b.get_x() + b.get_width() / 2, b.get_height() * 0.5,
                     f"{b.get_height():.2f}", ha="center", va="center",
                     fontsize=9, color="#FFFFFF")
    for b in list(b2):
        axes[1].text(b.get_x() + b.get_width() / 2, b.get_height() * 0.5,
                     f"{b.get_height():.2f}", ha="center", va="center",
                     fontsize=9, color=INK_2)
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(deep)
    axes[1].set_ylim(0, max(pred + real) * 1.18)
    axes[1].legend(fontsize=9, loc="lower right")
    # Note: Q is a gamma-discounted value while the reported return is
    # undiscounted, so a small undershoot is expected and is NOT evidence of
    # pessimism. What matters is that neither agent OVERestimates.
    style(axes[1], "episode value", None,
          "b  Value calibration (gap above; γ-discounted)")

    # (c) seed-to-seed spread of the final policy
    finals = (curves[curves.episode > curves.episode.max() - 200]
              .groupby(["agent", "seed"])["return"].mean().reset_index())
    agents = ["DDQN", "DQN", "Tabular-Q"]
    for i, agent in enumerate(agents):
        vals = finals[finals.agent == agent]["return"].values
        axes[2].scatter([i] * len(vals), vals, s=70,
                        color=AGENT_COLOR[agent], zorder=4,
                        edgecolor=SURFACE, linewidth=1.5)
        axes[2].hlines(vals.mean(), i - 0.22, i + 0.22,
                       color=AGENT_COLOR[agent], lw=2.4, zorder=3)
        axes[2].text(i + 0.3, vals.mean(), f"sd {vals.std():.2f}",
                     fontsize=8.5, color=INK_2, va="center")
    axes[2].set_xticks(range(len(agents)))
    axes[2].set_xticklabels(agents)
    axes[2].set_xlim(-0.5, len(agents) - 0.2)
    style(axes[2], "final training return", None, "c  Seed-to-seed stability")

    fig.suptitle("Figure 3  |  Convergence and stability checks "
                 "(performed before applying LIME)",
                 x=0.005, ha="left", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.92])
    save(fig, "fig3_convergence.png")


# =========================================================================== #
# Figure 4 - held-out performance
# =========================================================================== #
def fig4_performance():
    ev = pd.read_csv(os.path.join(RESULTS, "evaluation.csv"))
    agg = ev.groupby("agent").agg(
        ret=("return", "mean"), ret_sd=("return", "std"),
        delivered=("delivered", "mean"),
        damage=("peak_damage", "mean"),
        viol=("safety_violation", "mean")).reindex(AGENT_ORDER)

    fig, axes = plt.subplots(1, 4, figsize=(15, 4.0))
    colors = [AGENT_COLOR[a] for a in agg.index]
    x = np.arange(len(agg))

    panels = [
        (agg.ret, "mean episode return", "a  Overall return", "{:.2f}"),
        (agg.delivered, "drug delivered (a.u.)", "b  Therapeutic delivery", "{:.1f}"),
        (agg.damage, "final damage index", "c  Tissue damage (lower better)", "{:.3f}"),
        (agg.viol * 100, "% of sessions", "d  Safety-limit violations", "{:.1f}"),
    ]
    for ax, (vals, ylab, title, fmt) in zip(axes, panels):
        bars = ax.bar(x, vals.values, color=colors, width=0.62, zorder=3)
        ax.set_xticks(x)
        ax.set_xticklabels(agg.index, rotation=22, ha="right", fontsize=9)
        style(ax, ylab, None, title)
        lo = min(0, vals.min() * 1.25)
        ax.set_ylim(lo, max(vals.max() * 1.22, 0.001))
        bar_labels(ax, bars, fmt)

    n_mol = ev.groupby(["agent", "seed"]).size().iloc[0]
    n_seeds = ev.seed.nunique()
    fig.suptitle(f"Figure 4  |  Held-out evaluation - all {n_mol} unseen drug "
                 f"candidates x {n_seeds} seeds",
                 x=0.005, ha="left", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.92])
    save(fig, "fig4_heldout_performance.png")


# =========================================================================== #
# Figure 5 - policy personalisation
# =========================================================================== #
def fig5_adaptation():
    traj = pd.read_csv(os.path.join(RESULTS, "trajectories.csv"))
    ev = pd.read_csv(os.path.join(RESULTS, "evaluation.csv"))
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))

    # (a) mean opening level achieved vs how hard the molecule is to deliver
    per_mol = traj.groupby(["compound", "difficulty"]).agg(
        mean_opening=("opening", "mean"),
        mean_pressure=("pressure", "mean")).reset_index()
    axes[0].scatter(per_mol.difficulty, per_mol.mean_opening, s=16,
                    color=AGENT_COLOR["DDQN"], alpha=0.45, zorder=3,
                    edgecolor="none")
    z = np.polyfit(per_mol.difficulty, per_mol.mean_opening, 1)
    xs = np.linspace(per_mol.difficulty.min(), per_mol.difficulty.max(), 50)
    axes[0].plot(xs, np.polyval(z, xs), color=INK, lw=1.8, ls="--", zorder=4)
    r = np.corrcoef(per_mol.difficulty, per_mol.mean_opening)[0, 1]
    axes[0].text(0.03, 0.95, f"r = {r:.2f}", transform=axes[0].transAxes,
                 fontsize=11, fontweight="bold", color=INK, va="top")
    axes[0].set_ylim(bottom=-0.03)
    style(axes[0], "mean barrier opening achieved", "CNS delivery difficulty",
          "a  DDQN personalises the target opening", grid_axis="both")

    # (b) duty cycle vs difficulty, binned - the fixed protocol is flat by
    #     construction, the learned policy is not
    sub = ev[ev.agent.isin(["DDQN", "Rule-based"])].copy()
    bins = np.linspace(sub.difficulty.min(), sub.difficulty.max(), 9)
    sub["bin"] = pd.cut(sub.difficulty, bins, include_lowest=True)
    centres = [(b.left + b.right) / 2 for b in sub["bin"].cat.categories]
    for agent in ["DDQN", "Rule-based"]:
        g = sub[sub.agent == agent].groupby("bin", observed=False)["wait_fraction"]
        m, sd = g.mean().values, g.std().values
        axes[1].fill_between(centres, m - sd, m + sd,
                             color=AGENT_COLOR[agent], alpha=0.16, lw=0, zorder=2)
        axes[1].plot(centres, m, color=AGENT_COLOR[agent], lw=2.2,
                     marker="o", ms=5, label=agent, zorder=3)
    style(axes[1], "fraction of session spent NOT sonicating",
          "CNS delivery difficulty", "b  Duty cycle vs difficulty",
          grid_axis="both")
    axes[1].legend(fontsize=9)

    # (c) WHERE the DDQN beats the tuned fixed protocol.
    #     A single protocol is a compromise: tuning puts it where it does best
    #     on average, which is the middle of the difficulty range.  So the
    #     learned policy's advantage is concentrated at the two extremes -
    #     exactly the molecules a one-size-fits-all setting serves worst.
    piv = (ev.pivot_table(index=["compound", "difficulty"], columns="agent",
                          values="return").reset_index())
    piv["gap"] = piv["DDQN"] - piv["Rule-based"]
    piv["quartile"] = pd.qcut(piv.difficulty, 4,
                              labels=["easiest", "easy", "hard", "hardest"])
    g = piv.groupby("quartile", observed=False)["gap"].mean()

    cols = [AGENT_COLOR["DDQN"] if v > 0 else "#e34948" for v in g.values]
    bars = axes[2].bar(range(len(g)), g.values, color=cols, width=0.62, zorder=3)
    axes[2].axhline(0, color=INK_2, lw=1.1, zorder=4)
    for b, v in zip(bars, g.values):
        axes[2].text(b.get_x() + b.get_width() / 2,
                     v + (0.07 if v > 0 else -0.07), f"{v:+.2f}",
                     ha="center", va="bottom" if v > 0 else "top",
                     fontsize=9, color=INK_2)
    axes[2].set_xticks(range(len(g)))
    axes[2].set_xticklabels(g.index, fontsize=9)
    axes[2].set_ylim(min(g.values) * 1.5 - 0.1, max(g.values) * 1.35)
    style(axes[2], "DDQN return minus fixed-protocol return",
          "molecule difficulty quartile",
          "c  Where the learned policy wins")

    fig.suptitle("Figure 5  |  What the learned policy actually does",
                 x=0.005, ha="left", fontsize=13, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.92])
    save(fig, "fig5_policy_adaptation.png")


# =========================================================================== #
# Figure 6 - example treatment sessions
# =========================================================================== #
def fig6_trajectories():
    traj = pd.read_csv(os.path.join(RESULTS, "trajectories.csv"))
    per_mol = traj.groupby("compound").difficulty.first().sort_values()
    easy, hard = per_mol.index[0], per_mol.index[-1]

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))
    cases = [(easy, "#1baf7a", f"easy to deliver\n(difficulty {per_mol.iloc[0]:.2f})"),
             (hard, "#2a78d6", f"hard to deliver\n(difficulty {per_mol.iloc[-1]:.2f})")]

    for var, ax, ylab, title in [
            ("opening", axes[0], "barrier opening", "a  Barrier opening"),
            ("delivered", axes[1], "cumulative drug delivered", "b  Drug delivered"),
            ("damage", axes[2], "cumulative damage index", "c  Tissue damage")]:
        for name, col, lab in cases:
            sub = traj[traj.compound == name]
            ax.plot(sub.step, sub[var], color=col, lw=2.2, zorder=3,
                    label=f"{name[:22]}\n{lab}")
        if var == "damage":
            ax.axhline(1.0, color="#e34948", lw=1.4, ls="--", zorder=2)
            ax.text(0.5, 1.02, "safety limit", fontsize=8.5, color="#e34948")
            ax.set_ylim(0, 1.15)
        style(ax, ylab, "sonication step", title)

    axes[0].legend(fontsize=8, loc="upper left")
    fig.suptitle("Figure 6  |  Two example treatment sessions under the trained "
                 "DDQN policy", x=0.005, ha="left", fontsize=13,
                 fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.90])
    save(fig, "fig6_trajectories.png")


# =========================================================================== #
# Figure 7 - global LIME importance
# =========================================================================== #
def fig7_lime_global():
    glob = pd.read_csv(os.path.join(RESULTS, "lime_global_importance.csv"))
    n_mol = int(glob["n"].max())
    glob = glob.sort_values("mean_abs_weight")

    fig, ax = plt.subplots(figsize=(8.5, 5.2))
    bars = ax.barh(glob.feature, glob.mean_abs_weight,
                   color=AGENT_COLOR["DDQN"], height=0.66, zorder=3)
    for b, v in zip(bars, glob.mean_abs_weight):
        ax.text(v + glob.mean_abs_weight.max() * 0.015,
                b.get_y() + b.get_height() / 2, f"{v:.3f}",
                fontsize=8.5, color=INK_2, va="center")
    style(ax, None, f"mean |LIME weight| across {n_mol} held-out molecules",
          "Figure 7  |  Global LIME feature importance for the opening decision",
          grid_axis="x")
    ax.set_xlim(0, glob.mean_abs_weight.max() * 1.18)
    fig.tight_layout()
    save(fig, "fig7_lime_global.png")


# =========================================================================== #
# Figure 8 - local LIME case studies
# =========================================================================== #
def fig8_lime_cases():
    cases = pd.read_csv(os.path.join(RESULTS, "lime_case_studies.csv"))
    compounds = cases.compound.unique()[:4]

    fig, axes = plt.subplots(1, len(compounds), figsize=(4.0 * len(compounds), 4.6))
    axes = np.atleast_1d(axes)

    for ax, name in zip(axes, compounds):
        sub = (cases[cases.compound == name]
               .reindex(cases[cases.compound == name]
                        .lime_weight.abs().sort_values().index))
        sub = sub.tail(7)
        colors = ["#2a78d6" if w > 0 else "#e34948" for w in sub.lime_weight]
        ax.barh(sub.feature, sub.lime_weight, color=colors, height=0.62, zorder=3)
        ax.axvline(0, color=INK_MUTED, lw=1)
        label = str(name)
        title = (f"{label[:24]}\n"
                 f"{'BBB+' if sub.bbb_label.iloc[0] == 1 else 'BBB-'}  |  "
                 f"action: {sub.chosen_action.iloc[0]}")
        style(ax, None, "LIME weight", title, grid_axis="x")
        ax.tick_params(axis="y", labelsize=8.5)

    fig.suptitle("Figure 8  |  Local LIME explanations - blue supports the chosen "
                 "action, red opposes it", x=0.005, ha="left", fontsize=13,
                 fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.90])
    save(fig, "fig8_lime_cases.png")


# =========================================================================== #
if __name__ == "__main__":
    print("=" * 70)
    print("STEP 6  |  Rendering figures")
    print("=" * 70)
    for fn in [fig0_pipeline, fig1_dataset, fig2_learning, fig3_convergence, fig4_performance,
               fig5_adaptation, fig6_trajectories, fig7_lime_global,
               fig8_lime_cases]:
        try:
            fn()
        except FileNotFoundError as e:
            print(f"   SKIPPED {fn.__name__}: missing input ({e.filename})")
    print(f"\n-> figures written to {FIGDIR}")


# =========================================================================== #
# Figure 0 - end-to-end project pipeline
# =========================================================================== #
def fig0_pipeline():
    """
    One diagram of the whole project, drawn to match the required workflow:
    dataset -> MDP -> training -> baselines -> convergence/stability -> XAI.

    The validation-before-XAI ordering is called out explicitly, because the
    brief requires it and it is the one hard ordering constraint in the spec.
    """
    import matplotlib.patches as mpatches

    fig, ax = plt.subplots(figsize=(14.2, 5.3))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    PHASE = [
        ("1", "DATA", AGENT_COLOR["DDQN"],
         "B3DB  7,807 compounds",
         ["RDKit: 8 descriptors", "clean -> 7,619",
          "measured logBB -> 992", "split 794 / 198"],
         "data_prep.py"),
        ("2", "ENVIRONMENT", "#6250d6",
         "MDP  (S, A, R, S')",
         ["state  12-dim", "actions  wait + 3x3", "reward  delivery - damage",
          "24 steps / session"],
         "environment.py"),
        ("3", "LEARNING", AGENT_COLOR["Tabular-Q"],
         "DDQN  +  baselines",
         ["DDQN  (proposed)", "DQN  (one-line ablation)",
          "Tabular-Q", "Rule-based  (tuned)"],
         "agents.py / train.py"),
        ("4", "VALIDATION", AGENT_COLOR["Rule-based"],
         "convergence + stability",
         ["TD-loss decay", "value calibration",
          "3 seeds, spread", "held-out: 198 molecules"],
         "train.py / figures.py"),
        ("5", "EXPLANATION", AGENT_COLOR["DQN"],
         "LIME on the policy",
         ["\u03C0(a|s) = softmax(Q/\u03C4)", "first decision of session",
          "all 198 explained", "global + per-candidate"],
         "lime_explain.py"),
    ]

    box_w, gap = 17.0, 3.1
    x0, y_top, box_h = 1.5, 93.0, 52.0

    for i, (num, phase, colour, headline, bullets_, fname) in enumerate(PHASE):
        x = x0 + i * (box_w + gap)

        # card
        ax.add_patch(mpatches.FancyBboxPatch(
            (x, y_top - box_h), box_w, box_h,
            boxstyle="round,pad=0,rounding_size=1.6",
            facecolor="#f2f5fa", edgecolor="none", zorder=2))
        # phase colour bar is avoided; use a filled header strip instead
        ax.add_patch(mpatches.FancyBboxPatch(
            (x, y_top - 9.5), box_w, 9.5,
            boxstyle="round,pad=0,rounding_size=1.6",
            facecolor=colour, edgecolor="none", zorder=3))
        ax.add_patch(mpatches.Rectangle(
            (x, y_top - 9.5), box_w, 3.0, facecolor=colour,
            edgecolor="none", zorder=3))

        ax.text(x + 1.5, y_top - 4.9, num, fontsize=12, fontweight="bold",
                color="#ffffff", va="center", ha="center", zorder=4)
        ax.text(x + 3.4, y_top - 4.9, phase, fontsize=11, fontweight="bold",
                color="#ffffff", va="center", ha="left", zorder=4)

        ax.text(x + 1.3, y_top - 14.6, headline, fontsize=10.2,
                fontweight="bold", color=INK, va="center", ha="left", zorder=4)

        for j, b in enumerate(bullets_):
            ax.text(x + 1.3, y_top - 21.2 - j * 5.6, b, fontsize=9.0,
                    color=INK_2, va="center", ha="left", zorder=4)

        ax.text(x + 1.3, y_top - box_h + 3.6, fname, fontsize=8.4,
                color=colour, va="center", ha="left", style="italic",
                fontweight="bold", zorder=4)

        if i < len(PHASE) - 1:
            ax.annotate("", xy=(x + box_w + gap - 0.5, y_top - box_h / 2),
                        xytext=(x + box_w + 0.5, y_top - box_h / 2),
                        arrowprops=dict(arrowstyle="-|>", lw=2.0,
                                        color=INK_MUTED, shrinkA=0, shrinkB=0),
                        zorder=5)

    # the one hard ordering rule in the brief
    x4 = x0 + 3 * (box_w + gap)
    x5 = x0 + 4 * (box_w + gap)
    ax.annotate("", xy=(x5 + box_w / 2, y_top - box_h - 8.0),
                xytext=(x4 + box_w / 2, y_top - box_h - 8.0),
                arrowprops=dict(arrowstyle="-|>", lw=2.0,
                                color="#e34948", shrinkA=0, shrinkB=0))
    ax.text((x4 + x5) / 2 + box_w / 2, y_top - box_h - 12.5,
            "required ordering: validate the policy BEFORE explaining it",
            fontsize=9.6, color="#e34948", ha="center", va="center",
            fontweight="bold")

    # outputs strip
    ax.text(x0, 14.0, "Outputs", fontsize=10.5, fontweight="bold",
            color=INK, va="center", ha="left")
    outs = ("summary.csv  ·  evaluation.csv  ·  training_curves.csv  ·  "
            "trajectories.csv  ·  lime_*.csv  ·  9 figures  ·  presentation")
    ax.text(x0 + 8.5, 14.0, outs, fontsize=9.4, color=INK_2,
            va="center", ha="left")
    ax.text(x0, 6.5, "one command reproduces all of it:", fontsize=9.2,
            color=INK_2, va="center", ha="left")
    ax.text(x0 + 24.5, 6.5, "python run_all.py", fontsize=9.6,
            color=AGENT_COLOR["DDQN"], va="center", ha="left",
            fontweight="bold", family="monospace")

    fig.suptitle("Figure 0  |  End-to-end project pipeline",
                 x=0.006, ha="left", fontsize=13.5, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.965])
    save(fig, "fig0_pipeline.png")
