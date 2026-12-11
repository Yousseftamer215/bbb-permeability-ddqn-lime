"""
================================================================================
 STEP 5 - XAI INTEGRATION:  LIME EXPLANATIONS OF THE DDQN POLICY
================================================================================
 Project : Blood-Brain Barrier (BBB) Permeability Enhancement for CNS Drug
           Design Using DDQN and LIME

 WHAT IS BEING EXPLAINED
 -----------------------
 A trained DDQN is a black box: it maps a 12-dim state to an acoustic exposure
 setting.  Before such a controller could ever be trusted near a patient, a
 clinician must be able to ask "why did it choose a HIGH-pressure burst for
 THIS drug candidate?".  LIME answers that by fitting a sparse, locally
 faithful linear surrogate around the state of interest.

 HOW THE Q-NETWORK IS WRAPPED FOR LIME
 -------------------------------------
 LIME's tabular explainer expects a probabilistic classifier.  The policy is
 turned into one by taking a temperature-scaled softmax over the Q-values:

        pi(a | s) = softmax( Q(s, .) / tau )

 Explaining class a is then exactly explaining "why is action a preferred in
 this state".  tau is small (0.5) so the distribution is sharply peaked on the
 greedy action, i.e. the surrogate explains the ACTUAL policy, not a smoothed
 version of it.

 OUTPUTS (results/)
   lime_global_importance.csv   mean |weight| per state feature (global view)
   lime_per_candidate.csv       top contributing features for each molecule
   lime_case_studies.csv        full local explanations for 4 example drugs
================================================================================
"""

from __future__ import annotations

import os
import warnings

import numpy as np
import pandas as pd
import torch
from lime.lime_tabular import LimeTabularExplainer

from agents import QNetwork
from environment import BBBOpeningEnv, STATE_NAMES, load_candidates

warnings.filterwarnings("ignore")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = os.path.join(ROOT, "results")

TAU = 0.5                 # softmax temperature (small -> sharp, near-greedy)
N_BACKGROUND = 4000       # states used to give LIME its feature distributions
N_EXPLAIN = 200       # molecules explained for the global aggregation
N_LIME_SAMPLES = 1500     # perturbations per local explanation


# --------------------------------------------------------------------------- #
# Load the trained policy
# --------------------------------------------------------------------------- #
def load_policy():
    ckpt = torch.load(os.path.join(RESULTS, "ddqn_agent.pt"), weights_only=False)
    net = QNetwork(ckpt["state_dim"], ckpt["n_actions"])
    net.load_state_dict(ckpt["state_dict"])
    net.eval()
    return net, ckpt["n_actions"]


def make_policy_proba(net):
    """Wrap the Q-network as a LIME-compatible predict_proba function."""
    def predict_proba(states: np.ndarray) -> np.ndarray:
        with torch.no_grad():
            q = net(torch.as_tensor(np.atleast_2d(states), dtype=torch.float32))
            return torch.softmax(q / TAU, dim=1).numpy()
    return predict_proba


# --------------------------------------------------------------------------- #
# Collect the state distribution the explainer needs
# --------------------------------------------------------------------------- #
def collect_states(net, pool, n_states: int, seed: int = 7):
    """Roll the greedy policy out and record the visited states."""
    env = BBBOpeningEnv(pool, seed=seed)
    states, meta = [], []
    rng = np.random.default_rng(seed)
    while len(states) < n_states:
        cid = int(rng.integers(len(pool)))
        s = env.reset(cid)
        t = 0
        while True:
            with torch.no_grad():
                a = int(net(torch.as_tensor(s, dtype=torch.float32)
                            .unsqueeze(0)).argmax(1).item())
            states.append(s.copy())
            meta.append({"compound": str(pool.names[cid]),
                         "difficulty": float(pool.difficulty[cid]),
                         "bbb_label": int(pool.labels[cid]),
                         "step": t, "action": a})
            s, _, done, _ = env.step(a)
            t += 1
            if done or len(states) >= n_states:
                break
    return np.array(states, dtype=np.float32), pd.DataFrame(meta)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> None:
    print("=" * 70)
    print("STEP 5  |  LIME explanations of the DDQN policy")
    print("=" * 70)

    net, n_actions = load_policy()
    predict_proba = make_policy_proba(net)
    train_pool, test_pool = load_candidates()

    print("-> collecting background state distribution ...")
    background, _ = collect_states(net, train_pool, N_BACKGROUND, seed=7)

    class_names = [BBBOpeningEnv.action_label(a) for a in range(n_actions)]
    explainer = LimeTabularExplainer(
        training_data=background,
        feature_names=STATE_NAMES,
        class_names=class_names,
        mode="classification",
        discretize_continuous=True,
        random_state=0,
    )

    # ------------------------------------------------------------------ #
    # Explain the FIRST decision of the session for many held-out molecules.
    # The first decision is the most interpretable one: the physiological
    # state is identical for every molecule (barrier intact, no damage, no
    # drug delivered), so any difference in the chosen action -- and in its
    # explanation -- must come from the molecule's own chemistry.
    # ------------------------------------------------------------------ #
    env = BBBOpeningEnv(test_pool, seed=11)
    rng = np.random.default_rng(3)
    n_explain = min(N_EXPLAIN, len(test_pool))
    print(f"-> explaining the opening decision for {n_explain} held-out molecules ...")
    cids = rng.choice(len(test_pool), n_explain, replace=False)

    global_rows, per_candidate = [], []
    for n, cid in enumerate(cids, 1):
        s = env.reset(int(cid))
        action = int(np.argmax(predict_proba(s)[0]))

        exp = explainer.explain_instance(
            s, predict_proba,
            labels=(action,),
            num_features=len(STATE_NAMES),
            num_samples=N_LIME_SAMPLES,
        )
        weights = dict(exp.as_map()[action])      # {feature_index: weight}

        for fidx, w in weights.items():
            global_rows.append({"feature": STATE_NAMES[fidx],
                                "weight": w,
                                "abs_weight": abs(w),
                                "action": class_names[action]})

        ranked = sorted(weights.items(), key=lambda kv: -abs(kv[1]))[:3]
        per_candidate.append({
            "compound": str(test_pool.names[cid]),
            "bbb_label": int(test_pool.labels[cid]),
            "difficulty": round(float(test_pool.difficulty[cid]), 3),
            "chosen_action": class_names[action],
            "top1_feature": STATE_NAMES[ranked[0][0]],
            "top1_weight": round(ranked[0][1], 4),
            "top2_feature": STATE_NAMES[ranked[1][0]],
            "top2_weight": round(ranked[1][1], 4),
            "top3_feature": STATE_NAMES[ranked[2][0]],
            "top3_weight": round(ranked[2][1], 4),
        })
        if n % 50 == 0:
            print(f"   {n}/{n_explain}")

    gdf = pd.DataFrame(global_rows)
    glob = (gdf.groupby("feature")
            .agg(mean_abs_weight=("abs_weight", "mean"),
                 mean_signed_weight=("weight", "mean"),
                 n=("weight", "size"))
            .sort_values("mean_abs_weight", ascending=False))
    glob.to_csv(os.path.join(RESULTS, "lime_global_importance.csv"))

    pcdf = pd.DataFrame(per_candidate)
    pcdf.to_csv(os.path.join(RESULTS, "lime_per_candidate.csv"), index=False)
    gdf.to_csv(os.path.join(RESULTS, "lime_raw_weights.csv"), index=False)

    # ------------------------------------------------------------------ #
    # Case studies: the two hardest and the two easiest molecules in the
    # explained sample, reported in full for the presentation.
    # ------------------------------------------------------------------ #
    print("-> building case studies ...")
    order = np.argsort(test_pool.difficulty[cids])
    picks = list(cids[order[:2]]) + list(cids[order[-2:]])

    case_rows = []
    for cid in picks:
        s = env.reset(int(cid))
        proba = predict_proba(s)[0]
        action = int(np.argmax(proba))
        exp = explainer.explain_instance(
            s, predict_proba, labels=(action,),
            num_features=len(STATE_NAMES), num_samples=N_LIME_SAMPLES)
        for fidx, w in exp.as_map()[action]:
            case_rows.append({
                "compound": str(test_pool.names[cid]),
                "bbb_label": int(test_pool.labels[cid]),
                "difficulty": round(float(test_pool.difficulty[cid]), 3),
                "chosen_action": class_names[action],
                "policy_confidence": round(float(proba[action]), 3),
                "feature": STATE_NAMES[fidx],
                "feature_value": round(float(s[fidx]), 4),
                "lime_weight": round(float(w), 4),
            })
    pd.DataFrame(case_rows).to_csv(
        os.path.join(RESULTS, "lime_case_studies.csv"), index=False)

    # ------------------------------------------------------------------ #
    print("\n--- GLOBAL LIME FEATURE IMPORTANCE (opening decision) ---------")
    print(glob.round(4).to_string())
    print("\n--- action distribution over explained molecules ---------------")
    print(pcdf["chosen_action"].value_counts().to_string())
    print("\n--- most frequent top-1 driver --------------------------------")
    print(pcdf["top1_feature"].value_counts().to_string())
    print(f"\n-> LIME outputs written to {RESULTS}")


if __name__ == "__main__":
    main()
