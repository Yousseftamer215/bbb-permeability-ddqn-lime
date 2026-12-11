"""
================================================================================
 STEP 4 - TRAINING  &  CONVERGENCE / STABILITY ANALYSIS
================================================================================
 Project : Blood-Brain Barrier (BBB) Permeability Enhancement for CNS Drug
           Design Using DDQN and LIME

 Trains the proposed DDQN agent and all baselines over several random seeds,
 records learning curves and the diagnostics needed for the required
 convergence and stability checks, then evaluates every agent greedily on a
 HELD-OUT set of drug candidates that were never seen during training.

 Outputs (results/)
   training_curves.csv   per-episode return for every agent x seed
   diagnostics.csv       TD-loss and mean Q-value traces for the deep agents
   evaluation.csv        per-episode test metrics for every agent x seed
   trajectories.csv      step-by-step traces of the trained DDQN (for figures)
   ddqn_agent.pt         trained DDQN weights (reused by the LIME step)
================================================================================
"""

from __future__ import annotations

import os
import time

import numpy as np
import pandas as pd
import torch

from agents import (DDQNAgent, DQNAgent, RandomAgent, RuleBasedAgent,
                    TabularQAgent)
from environment import BBBOpeningEnv, load_candidates

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESULTS = os.path.join(ROOT, "results")
os.makedirs(RESULTS, exist_ok=True)

TRAIN_EPISODES = 2500
SEEDS = [0, 1, 2]
# Evaluation uses EVERY held-out molecule exactly once (see main()), so the
# agents are compared on the whole unseen set rather than a sample of it.

LEARNING_AGENTS = {"DDQN": DDQNAgent, "DQN": DQNAgent, "Tabular-Q": TabularQAgent}
FIXED_AGENTS = {"Rule-based": RuleBasedAgent, "Random": RandomAgent}


def make_agent(cls, env, seed, rule_based_config=None):
    """Instantiate an agent, passing only the arguments its constructor takes."""
    if cls in (DDQNAgent, DQNAgent):
        return cls(env.state_dim, env.n_actions, seed=seed,
                   eps_decay_steps=int(0.6 * TRAIN_EPISODES * 24))
    if cls is TabularQAgent:
        return cls(env.n_actions, seed=seed,
                   eps_decay_steps=int(0.6 * TRAIN_EPISODES * 24))
    if cls is RuleBasedAgent and rule_based_config is not None:
        target, action = rule_based_config
        return cls(env.n_actions, target_opening=target,
                   sonication_action=action)
    return cls(env.n_actions, seed=seed)


# --------------------------------------------------------------------------- #
# Training
# --------------------------------------------------------------------------- #
def train_agent(agent, env, episodes: int) -> list[float]:
    """Standard online RL loop; returns the per-episode return."""
    returns = []
    for _ in range(episodes):
        state = env.reset()
        total = 0.0
        while True:
            action = agent.act(state)
            next_state, reward, done, _ = env.step(action)
            agent.observe(state, action, reward, next_state, done)
            agent.learn()
            state = next_state
            total += reward
            if done:
                break
        returns.append(total)
    return returns


# --------------------------------------------------------------------------- #
# Fair tuning of the rule-based baseline
# --------------------------------------------------------------------------- #
def tune_rule_based(train_pool, n_molecules: int = 400, seed: int = 7):
    """
    Grid-search the rule-based controller's two hyper-parameters.

    Why this exists: comparing a tuned RL agent against a hand-picked fixed
    protocol is not a fair fight, and it is the first thing a reader should
    object to.  We therefore sweep every (target_opening, sonication_action)
    pair and give the baseline its BEST configuration before comparing.

    The sweep uses TRAINING molecules only.  Tuning on the held-out set would
    leak test information into the baseline, so the selected configuration is
    chosen without ever seeing the test pool.

    Returns (target_opening, sonication_action, score, full_results_dataframe).
    """
    env = BBBOpeningEnv(train_pool, seed=77)
    ids = np.random.default_rng(seed).choice(
        len(train_pool), min(n_molecules, len(train_pool)), replace=False)

    def score(agent) -> float:
        totals = []
        for cid in ids:
            state = env.reset(int(cid))
            total = 0.0
            while True:
                state, reward, done, _ = env.step(agent.act(state))
                total += reward
                if done:
                    break
            totals.append(total)
        return float(np.mean(totals))

    rows = []
    for target in [0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.60, 0.70, 0.80]:
        for action in range(1, env.n_actions):
            rows.append({
                "target_opening": target,
                "sonication_action": action,
                "action_label": BBBOpeningEnv.action_label(action),
                "train_score": score(RuleBasedAgent(env.n_actions, target, action)),
            })

    results = pd.DataFrame(rows).sort_values("train_score", ascending=False)
    best = results.iloc[0]
    return (float(best.target_opening), int(best.sonication_action),
            float(best.train_score), results)


# --------------------------------------------------------------------------- #
# Evaluation on unseen molecules
# --------------------------------------------------------------------------- #
def evaluate_agent(agent, env, episodes: int, candidate_ids) -> pd.DataFrame:
    """Greedy roll-outs on held-out drug candidates; one row per episode."""
    rows = []
    for cid in candidate_ids[:episodes]:
        state = env.reset(int(cid))

        # Value the agent PREDICTS for this session before it starts:
        # V(s0) = max_a Q(s0, a).  Comparing this with the return the episode
        # actually yields is the correct over/under-estimation check - both
        # quantities refer to the same thing (the whole remaining episode).
        if hasattr(agent, "q_values"):
            predicted_value = float(agent.q_values(state).max())
        else:
            predicted_value = float("nan")

        total, steps = 0.0, 0
        actions = []
        while True:
            action = agent.act(state, greedy=True)
            actions.append(action)
            state, reward, done, info = env.step(action)
            total += reward
            steps += 1
            if done:
                break
        rows.append({
            "compound": info["compound"],
            "difficulty": info["difficulty"],
            "return": total,
            "delivered": info["delivered"],
            "peak_damage": info["damage"],
            "safety_violation": int(info["safety_violation"]),
            "steps": steps,
            "mean_action": float(np.mean(actions)),
            "wait_fraction": float(np.mean([a == 0 for a in actions])),
            "predicted_value": predicted_value,
            "value_bias": predicted_value - total,
        })
    return pd.DataFrame(rows)


def record_trajectories(agent, env, candidate_ids) -> pd.DataFrame:
    """Step-by-step traces of the trained policy, used for the results figures."""
    rows = []
    for cid in candidate_ids:
        state = env.reset(int(cid))
        t = 0
        while True:
            action = agent.act(state, greedy=True)
            state, reward, done, info = env.step(action)
            rows.append({
                "compound": info["compound"],
                "difficulty": info["difficulty"],
                "step": t,
                "action": action,
                "action_label": BBBOpeningEnv.action_label(action),
                "pressure": info["pressure"],
                "duration": info["duration"],
                "opening": info["opening"],
                "damage": info["damage"],
                "delivered": info["delivered"],
                "reward": reward,
            })
            t += 1
            if done:
                break
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> None:
    print("=" * 70)
    print("STEP 4  |  Training DDQN + baselines")
    print("=" * 70)

    train_pool, test_pool = load_candidates()
    print(f"train molecules: {len(train_pool)}   held-out molecules: {len(test_pool)}")

    # Give the rule-based baseline its best configuration BEFORE comparing,
    # using training molecules only.  See tune_rule_based() for why.
    print("\n-> tuning the rule-based baseline on training molecules ...")
    rb_target, rb_action, rb_score, rb_results = tune_rule_based(train_pool)
    rb_results.to_csv(os.path.join(RESULTS, "rule_based_tuning.csv"), index=False)
    print(f"   best config: target_opening={rb_target:.2f}, "
          f"action={BBBOpeningEnv.action_label(rb_action)} "
          f"(train score {rb_score:.3f}, {len(rb_results)} configs swept)")

    # every held-out molecule, once, in a fixed order shared by all agents
    eval_ids = np.random.default_rng(123).permutation(len(test_pool))
    EVAL_EPISODES = len(eval_ids)
    print(f"evaluating on all {EVAL_EPISODES} held-out molecules")

    curves, diagnostics, evaluations = [], [], []
    best_ddqn, best_ddqn_score = None, -np.inf

    for seed in SEEDS:
        print(f"\n--- seed {seed} " + "-" * 50)

        # ---------------- learning agents ---------------- #
        for name, cls in LEARNING_AGENTS.items():
            env = BBBOpeningEnv(train_pool, seed=seed)
            agent = make_agent(cls, env, seed)

            t0 = time.time()
            returns = train_agent(agent, env, TRAIN_EPISODES)
            elapsed = time.time() - t0

            curves.append(pd.DataFrame({
                "agent": name, "seed": seed,
                "episode": np.arange(len(returns)), "return": returns}))

            if hasattr(agent, "loss_history") and agent.loss_history:
                step = max(1, len(agent.loss_history) // 2000)
                diagnostics.append(pd.DataFrame({
                    "agent": name, "seed": seed,
                    "update": np.arange(0, len(agent.loss_history), step),
                    "td_loss": agent.loss_history[::step],
                    "mean_q": agent.q_history[::step]}))

            eval_env = BBBOpeningEnv(test_pool, seed=seed + 500)
            ev = evaluate_agent(agent, eval_env, EVAL_EPISODES, eval_ids)
            ev["agent"], ev["seed"] = name, seed
            evaluations.append(ev)

            print(f"  {name:<10} train {np.mean(returns[-200:]):7.3f} | "
                  f"test {ev['return'].mean():7.3f} | "
                  f"viol {100 * ev['safety_violation'].mean():5.1f}% | "
                  f"{elapsed:5.1f}s")

            if name == "DDQN" and ev["return"].mean() > best_ddqn_score:
                best_ddqn_score, best_ddqn = ev["return"].mean(), agent

        # ---------------- fixed-policy baselines ---------------- #
        for name, cls in FIXED_AGENTS.items():
            env = BBBOpeningEnv(train_pool, seed=seed)
            agent = make_agent(cls, env, seed,
                               rule_based_config=(rb_target, rb_action))
            eval_env = BBBOpeningEnv(test_pool, seed=seed + 500)
            ev = evaluate_agent(agent, eval_env, EVAL_EPISODES, eval_ids)
            ev["agent"], ev["seed"] = name, seed
            evaluations.append(ev)
            print(f"  {name:<10} train {'   n/a':>7} | "
                  f"test {ev['return'].mean():7.3f} | "
                  f"viol {100 * ev['safety_violation'].mean():5.1f}%")

    # ---------------- persist ---------------- #
    pd.concat(curves).to_csv(os.path.join(RESULTS, "training_curves.csv"), index=False)
    pd.concat(diagnostics).to_csv(os.path.join(RESULTS, "diagnostics.csv"), index=False)
    pd.concat(evaluations).to_csv(os.path.join(RESULTS, "evaluation.csv"), index=False)

    traj_env = BBBOpeningEnv(test_pool, seed=999)
    traj = record_trajectories(best_ddqn, traj_env, eval_ids)
    traj.to_csv(os.path.join(RESULTS, "trajectories.csv"), index=False)

    torch.save({"state_dict": best_ddqn.online.state_dict(),
                "state_dim": traj_env.state_dim,
                "n_actions": traj_env.n_actions},
               os.path.join(RESULTS, "ddqn_agent.pt"))

    # ---------------- summary ---------------- #
    ev_all = pd.concat(evaluations)
    summary = (ev_all.groupby("agent")
               .agg(mean_return=("return", "mean"),
                    std_return=("return", "std"),
                    delivered=("delivered", "mean"),
                    peak_damage=("peak_damage", "mean"),
                    violation_rate=("safety_violation", "mean"))
               .sort_values("mean_return", ascending=False))
    summary.to_csv(os.path.join(RESULTS, "summary.csv"))
    print("\n" + "=" * 70)
    print("HELD-OUT EVALUATION SUMMARY")
    print("=" * 70)
    print(summary.round(4).to_string())
    print(f"\n-> results written to {RESULTS}")


if __name__ == "__main__":
    main()
