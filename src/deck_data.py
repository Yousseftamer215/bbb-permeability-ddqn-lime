"""
================================================================================
 STEP 7a - COLLECT HEADLINE NUMBERS FOR THE PRESENTATION
================================================================================
 Reads everything produced by train.py / lime_explain.py and writes a single
 results/deck_data.json.  The presentation generator reads that file, so no
 number in the deck is ever typed by hand - the slides always match the run.
================================================================================
"""

from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = os.path.join(ROOT, "results")


def main() -> dict:
    ev = pd.read_csv(os.path.join(RESULTS, "evaluation.csv"))
    curves = pd.read_csv(os.path.join(RESULTS, "training_curves.csv"))
    traj = pd.read_csv(os.path.join(RESULTS, "trajectories.csv"))
    glob = pd.read_csv(os.path.join(RESULTS, "lime_global_importance.csv"))
    per_cand = pd.read_csv(os.path.join(RESULTS, "lime_per_candidate.csv"))
    dataset = pd.read_csv(os.path.join(ROOT, "data", "processed",
                                       "bbb_candidates.csv"))

    # the actual RL candidate pools, so slide counts can never drift from code
    sys.path.insert(0, HERE)
    from environment import load_candidates
    train_pool, test_pool = load_candidates()

    agents = (ev.groupby("agent")
              .agg(ret=("return", "mean"),
                   ret_sd=("return", "std"),
                   delivered=("delivered", "mean"),
                   damage=("peak_damage", "mean"),
                   viol=("safety_violation", "mean"),
                   wait=("wait_fraction", "mean"))
              .round(4))

    ddqn = agents.loc["DDQN"]
    rule = agents.loc["Rule-based"]
    dqn = agents.loc["DQN"]

    # seed-to-seed stability of the final policy
    finals = (curves[curves.episode > curves.episode.max() - 200]
              .groupby(["agent", "seed"])["return"].mean().reset_index())
    stability = (finals.groupby("agent")["return"]
                 .agg(["mean", "std"]).round(4).to_dict("index"))

    # personalisation: correlation between molecule difficulty and the
    # mean barrier opening the DDQN drives it to
    per_mol = traj.groupby(["compound", "difficulty"]).agg(
        mean_opening=("opening", "mean")).reset_index()
    r_personalise = float(np.corrcoef(per_mol.difficulty,
                                      per_mol.mean_opening)[0, 1])

    # Per-molecule comparison against the tuned rule-based protocol, split by
    # how hard the molecule is to deliver.  This is what shows WHERE a single
    # fixed protocol fails: it is a compromise, so it holds up in the middle
    # of the difficulty range and loses at both ends.
    piv = (ev.pivot_table(index=["compound", "difficulty"], columns="agent",
                          values="return").reset_index())
    piv["gap"] = piv["DDQN"] - piv["Rule-based"]
    win_rate = float((piv["gap"] > 0).mean())
    piv["quartile"] = pd.qcut(piv.difficulty, 4,
                              labels=["easiest", "easy", "hard", "hardest"])
    quartile_gaps = {
        str(q): {"mean_gap": round(float(g.gap.mean()), 3),
                 "ddqn_win_pct": round(100 * float((g.gap > 0).mean()), 0)}
        for q, g in piv.groupby("quartile", observed=False)
    }

    data = {
        "dataset": {
            "n_compounds": int(len(dataset)),
            "n_bbb_pos": int(dataset.bbb_label.sum()),
            "n_bbb_neg": int((1 - dataset.bbb_label).sum()),
            "pct_bbb_pos": round(100 * float(dataset.bbb_label.mean()), 1),
            "n_measured_logbb": int(dataset.has_measured_logBB.sum()),
            "n_descriptors": 8,
            "n_train": len(train_pool),
            "n_test": len(test_pool),
            "n_rl_pool": len(train_pool) + len(test_pool),
            "n_distinct_difficulty_test": int(
                len(np.unique(test_pool.difficulty))),
        },
        "agents": {k: {kk: float(vv) for kk, vv in v.items()}
                   for k, v in agents.to_dict("index").items()},
        "stability": stability,
        "headline": {
            "ddqn_return": float(ddqn.ret),
            "rule_return": float(rule.ret),
            "dqn_return": float(dqn.ret),
            "uplift_vs_rule_pct": round(
                100 * (ddqn.ret - rule.ret) / abs(rule.ret), 1),
            "uplift_vs_dqn_pct": round(
                100 * (ddqn.ret - dqn.ret) / abs(dqn.ret), 1),
            "damage_reduction_vs_rule_pct": round(
                100 * (rule.damage - ddqn.damage) / rule.damage, 1),
            "delivery_change_vs_rule_pct": round(
                100 * (ddqn.delivered - rule.delivered) / rule.delivered, 1),
            # Where the DDQN's advantage actually comes from.  With a FAIRLY
            # TUNED rule-based baseline it is not "lower damage" - it is a
            # better net point on the delivery/damage curve, concentrated at
            # the extremes of the difficulty range where one fixed protocol
            # cannot be right for everyone.
            "win_rate_vs_rule_pct": round(100 * float(win_rate), 1),
            "damage_efficiency_ddqn": round(
                float(ddqn.delivered / ddqn.damage), 1),
            "damage_efficiency_rule": round(
                float(rule.delivered / rule.damage), 1),
            "quartile_gaps": quartile_gaps,
            "ddqn_violation_pct": round(100 * float(ddqn.viol), 2),
            "rule_violation_pct": round(100 * float(rule.viol), 2),
            "random_violation_pct": round(100 * float(agents.loc["Random"].viol), 1),
            "damage_change_vs_rule_pct": round(
                100 * (ddqn.damage - rule.damage) / rule.damage, 1),
            "ddqn_seed_sd": round(float(stability["DDQN"]["std"]), 3),
            "dqn_seed_sd": round(float(stability["DQN"]["std"]), 3),
            "personalisation_r": round(r_personalise, 3),
        },
        "lime": {
            "top_features": glob.head(5)[
                ["feature", "mean_abs_weight"]].round(4).to_dict("records"),
            "top1_counts": per_cand.top1_feature.value_counts()
                            .head(5).to_dict(),
            "action_counts": per_cand.chosen_action.value_counts()
                              .head(6).to_dict(),
            "n_explained": int(len(per_cand)),
        },
    }

    out = os.path.join(RESULTS, "deck_data.json")
    with open(out, "w") as fh:
        json.dump(data, fh, indent=2)
    print(json.dumps(data["headline"], indent=2))
    print(f"\n-> {out}")
    return data


if __name__ == "__main__":
    main()
