"""
================================================================================
 STEP 2 - MDP / REINFORCEMENT-LEARNING ENVIRONMENT
================================================================================
 Project : Blood-Brain Barrier (BBB) Permeability Enhancement for CNS Drug
           Design Using DDQN and LIME

 WHAT THIS FILE IS
 -----------------
 A simulation environment for *focused-ultrasound + microbubble mediated
 transient BBB opening*.  Each episode is one treatment session for one drug
 candidate drawn from the B3DB dataset.  The agent repeatedly chooses an
 acoustic exposure setting; the environment advances a coupled model of
 (i) barrier opening, (ii) drug accumulation in brain tissue and
 (iii) accumulated tissue damage.

 WHY A SIMULATOR
 ---------------
 There is no public dataset of per-patient, per-pulse BBB-opening trajectories;
 such data exist only inside individual clinical trials.  The standard practice
 in RL-for-healthcare is therefore to build a mechanistic simulator and ground
 its *inputs* in real data.  Here the drug-side of the state is 100% real
 (B3DB measured permeability + RDKit descriptors) and the physics side follows
 the saturating-opening / superlinear-damage relationships reported in the
 focused-ultrasound literature.  This is stated openly in the report.

================================================================================
 FORMAL MDP SPECIFICATION   (required deliverable #1)
================================================================================
 STATE SPACE  S  subset of R^12   (all components normalised to ~[0, 1])
 --------------------------------------------------------------------
   Drug-candidate block (static within an episode, from B3DB + RDKit):
     s0  MolWt_n                molecular weight, scaled
     s1  MolLogP_n              lipophilicity, scaled
     s2  TPSA_n                 topological polar surface area, scaled
     s3  NumHDonors_n           H-bond donors, scaled
     s4  NumHAcceptors_n        H-bond acceptors, scaled
     s5  NumRotatableBonds_n    flexibility, scaled
     s6  passive_permeability   measured ability to cross the INTACT barrier
   Physiological block (dynamic, updated every step):
     s7  opening_level          current barrier opening, 0 = intact, 1 = max
     s8  damage                 accumulated tissue damage index, 0..1+
     s9  delivered              cumulative drug delivered to brain, normalised
     s10 time_frac              fraction of the session elapsed
     s11 last_pressure          acoustic pressure used at the previous step

 ACTION SPACE  A  = {0, ..., 9}   (10 discrete actions)
 -------------------------------------------------------------------
   a = 0                 : NO sonication - inter-burst wait, barrier reseals
   a = 1 .. 9            : a 3 x 3 grid of sonication settings
       pressure  p in {0.25, 0.50, 0.75}  (normalised peak-negative pressure)
       duration  d in {0.25, 0.50, 1.00}  (normalised burst length)
       a = 1 + 3 * pressure_idx + duration_idx
   The explicit wait action is what lets the agent hold a LOW opening level
   for molecules that already cross the barrier on their own.

 TRANSITION DYNAMICS  S'
 -----------------------
   dose          = p * d                                    (acoustic dose)
   opening'      = clip( opening + K_OPEN * dose * (1 - opening)
                                 - K_CLOSE * opening , 0, 1 )
                   -> saturating opening with spontaneous barrier resealing
   perm_eff      = passive_permeability
                   + (1 - passive_permeability) * opening' * transport_gain
                   -> opening only helps a molecule to the extent it was
                      BLOCKED to begin with; large/polar molecules gain most
   delivered'    = delivered + perm_eff * DT
   damage'       = damage + K_SUSTAIN * opening' ** 2          # oedema risk
                           + K_ACOUSTIC * d * (p ** DAMAGE_EXPONENT)  # cavitation
                   -> two distinct injury channels: holding the barrier open
                      is harmful in itself, and high peak-negative pressure is
                      superlinearly harmful (inertial-cavitation threshold).
                      Consequence: a LONG, LOW-pressure exposure is a safer way
                      to reach a given opening level than a SHORT, HIGH-pressure
                      one - a policy insight the agent has to discover.
   time_frac'    = (t + 1) / MAX_STEPS

 REWARD FUNCTION  R
 ------------------
   r =  W_DELIVER * delta_delivered * (0.5 + cns_difficulty)   # therapeutic gain
      - W_DAMAGE  * delta_damage                               # safety cost
      - W_EFFORT  * dose * 0.1                                 # energy/effort
      - SAFETY_PENALTY          if damage' > DAMAGE_LIMIT      # hard violation
      + COMPLETION_BONUS        if the session ends safely
   The therapeutic term is weighted by cns_difficulty so that successfully
   delivering a drug that CANNOT normally cross is worth more than boosting a
   drug that already crosses freely - which is the actual clinical motivation.

 TERMINATION
 -----------
   - damage exceeds DAMAGE_LIMIT  -> terminal, large negative reward
   - MAX_STEPS sonication steps elapsed -> terminal, completion bonus
================================================================================
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------- #
# Physical / reward constants  (documented above)
# --------------------------------------------------------------------------- #
K_OPEN = 1.10           # how fast the barrier opens per unit acoustic dose
K_CLOSE = 0.08          # spontaneous resealing rate per step
TRANSPORT_GAIN = 0.95   # maximum achievable fraction of the blocked transport
K_SUSTAIN = 0.060       # injury from holding the barrier open (oedema channel)
K_ACOUSTIC = 0.050      # injury from acoustic exposure (cavitation channel)
DAMAGE_EXPONENT = 2.2   # superlinear pressure dependence (cavitation threshold)
DAMAGE_LIMIT = 1.00     # hard safety ceiling -> episode aborted
DT = 1.0                # time increment per sonication step

W_DELIVER = 1.00        # therapeutic gain weight
W_DAMAGE = 11.0         # safety weight (damage is a small-magnitude index)
W_EFFORT = 0.05         # energy / exposure-effort weight
SAFETY_PENALTY = 10.0
COMPLETION_BONUS = 1.0

MAX_STEPS = 24          # sonication steps in one treatment session

PRESSURE_LEVELS = np.array([0.25, 0.50, 0.75])
DURATION_LEVELS = np.array([0.25, 0.50, 1.00])
N_ACTIONS = 1 + len(PRESSURE_LEVELS) * len(DURATION_LEVELS)   # +1 wait action

STATE_NAMES = [
    "MolWt", "MolLogP", "TPSA", "NumHDonors", "NumHAcceptors",
    "NumRotatableBonds", "passive_permeability",
    "opening_level", "damage", "delivered", "time_frac", "last_pressure",
]
STATE_DIM = len(STATE_NAMES)

# Descriptor columns taken from the prepared dataset, in state order
_DESCRIPTOR_COLS = [
    "MolWt", "MolLogP", "TPSA", "NumHDonors",
    "NumHAcceptors", "NumRotatableBonds",
]


# --------------------------------------------------------------------------- #
# Candidate pool
# --------------------------------------------------------------------------- #
@dataclass
class CandidatePool:
    """
    Holds the real B3DB molecules, min-max normalised, ready to be sampled as
    episode contexts.  Train/test molecules are kept strictly separate so that
    evaluation measures generalisation to UNSEEN drug candidates.
    """

    features: np.ndarray                 # (n, 6) normalised descriptors
    passive: np.ndarray                  # (n,)   passive permeability
    difficulty: np.ndarray               # (n,)   1 - passive
    names: np.ndarray                    # (n,)   compound names
    labels: np.ndarray                   # (n,)   BBB+ / BBB-
    raw: pd.DataFrame = field(repr=False, default=None)

    def __len__(self) -> int:
        return len(self.passive)


def load_candidates(csv_path: str | None = None,
                    test_fraction: float = 0.2,
                    seed: int = 42,
                    measured_only: bool = True) -> tuple[CandidatePool,
                                                         CandidatePool]:
    """
    Load the processed B3DB table and split it into train / test pools.

    `measured_only=True` (the default) restricts the RL candidate pool to the
    compounds that carry a CURATED NUMERIC logBB.  This matters more than it
    looks.  B3DB has a measured logBB for 992 of the 7,619 cleaned compounds;
    the rest carry only a binary BBB+/BBB- label, which `data_prep.py` imputes
    with the mean permeability of its class.  Training on the imputed pool
    means ~87% of molecules share one of just two difficulty values, so any
    "the policy adapts to difficulty" correlation would be driven by two
    clusters rather than by a real continuum.

    Using measured compounds only costs pool size but buys a genuinely
    continuous, genuinely measured difficulty signal - which is what every
    personalisation claim in the results rests on.  The full 7,619-compound
    table is still what the dataset analysis and Figure 1 describe.
    """
    if csv_path is None:
        here = os.path.dirname(os.path.abspath(__file__))
        csv_path = os.path.join(os.path.dirname(here),
                                "data", "processed", "bbb_candidates.csv")
    df = pd.read_csv(csv_path)
    if measured_only:
        df = df[df["has_measured_logBB"] == 1].reset_index(drop=True)

    # Min-max normalise descriptors using robust 1st/99th percentiles so a
    # handful of extreme molecules cannot squash the whole feature range.
    norm = df[_DESCRIPTOR_COLS].copy()
    for col in _DESCRIPTOR_COLS:
        lo, hi = df[col].quantile(0.01), df[col].quantile(0.99)
        norm[col] = ((df[col] - lo) / (hi - lo)).clip(0, 1)

    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(df))
    n_test = int(len(df) * test_fraction)
    test_idx, train_idx = idx[:n_test], idx[n_test:]

    def _build(sel) -> CandidatePool:
        return CandidatePool(
            features=norm.values[sel].astype(np.float32),
            passive=df["passive_permeability"].values[sel].astype(np.float32),
            difficulty=df["cns_difficulty"].values[sel].astype(np.float32),
            names=df["compound_name"].values[sel],
            labels=df["bbb_label"].values[sel],
            raw=df.iloc[sel].reset_index(drop=True),
        )

    return _build(train_idx), _build(test_idx)


# --------------------------------------------------------------------------- #
# Environment
# --------------------------------------------------------------------------- #
class BBBOpeningEnv:
    """
    Gym-style environment.  `reset()` samples a drug candidate and returns the
    initial 12-dim state; `step(action)` applies one sonication burst.
    """

    def __init__(self, pool: CandidatePool, seed: int = 0):
        self.pool = pool
        self.rng = np.random.default_rng(seed)
        self.n_actions = N_ACTIONS
        self.state_dim = STATE_DIM
        self._reset_internal(0)

    # -- helpers ---------------------------------------------------------- #
    @staticmethod
    def decode_action(action: int) -> tuple[float, float]:
        """Map a discrete action index to (pressure, duration). 0 = wait."""
        action = int(action)
        if action == 0:
            return 0.0, 0.0
        p_idx, d_idx = divmod(action - 1, len(DURATION_LEVELS))
        return float(PRESSURE_LEVELS[p_idx]), float(DURATION_LEVELS[d_idx])

    @staticmethod
    def action_label(action: int) -> str:
        """Human-readable action name, used in figures and LIME reports."""
        action = int(action)
        if action == 0:
            return "WAIT"
        p_idx, d_idx = divmod(action - 1, len(DURATION_LEVELS))
        return (f"P{['lo', 'md', 'hi'][p_idx]}"
                f"-D{['sh', 'md', 'lg'][d_idx]}")

    def _reset_internal(self, candidate_idx: int) -> None:
        self.idx = candidate_idx
        self.descriptors = self.pool.features[candidate_idx]
        self.passive = float(self.pool.passive[candidate_idx])
        self.difficulty = float(self.pool.difficulty[candidate_idx])
        self.opening = 0.0
        self.damage = 0.0
        self.delivered = 0.0
        self.last_pressure = 0.0
        self.t = 0

    def _observe(self) -> np.ndarray:
        return np.concatenate([
            self.descriptors,
            [self.passive,
             self.opening,
             min(self.damage, 1.5),
             min(self.delivered / MAX_STEPS, 1.0),
             self.t / MAX_STEPS,
             self.last_pressure],
        ]).astype(np.float32)

    # -- API -------------------------------------------------------------- #
    def reset(self, candidate_idx: int | None = None) -> np.ndarray:
        if candidate_idx is None:
            candidate_idx = int(self.rng.integers(len(self.pool)))
        self._reset_internal(candidate_idx)
        return self._observe()

    def step(self, action: int) -> tuple[np.ndarray, float, bool, dict]:
        pressure, duration = self.decode_action(action)
        dose = pressure * duration

        # --- barrier opening dynamics (saturating + resealing) ----------- #
        self.opening = float(np.clip(
            self.opening + K_OPEN * dose * (1.0 - self.opening)
            - K_CLOSE * self.opening, 0.0, 1.0))

        # --- drug transport across the (now partially open) barrier ------ #
        perm_eff = self.passive + (1.0 - self.passive) * self.opening * TRANSPORT_GAIN
        d_delivered = perm_eff * DT
        self.delivered += d_delivered

        # --- tissue damage accumulation (two injury channels) ------------ #
        d_damage = (K_SUSTAIN * self.opening ** 2                      # oedema
                    + K_ACOUSTIC * duration * (pressure ** DAMAGE_EXPONENT))
        self.damage += d_damage

        # --- reward ------------------------------------------------------ #
        reward = (W_DELIVER * d_delivered * (0.5 + self.difficulty)
                  - W_DAMAGE * d_damage
                  - W_EFFORT * dose * 0.1)

        self.t += 1
        self.last_pressure = pressure

        violated = self.damage > DAMAGE_LIMIT
        done = violated or self.t >= MAX_STEPS
        if violated:
            reward -= SAFETY_PENALTY
        elif done:
            reward += COMPLETION_BONUS

        info = {
            "pressure": pressure,
            "duration": duration,
            "opening": self.opening,
            "damage": self.damage,
            "delivered": self.delivered,
            "safety_violation": bool(violated),
            "compound": str(self.pool.names[self.idx]),
            "difficulty": self.difficulty,
        }
        return self._observe(), float(reward), bool(done), info


# --------------------------------------------------------------------------- #
# Quick self-test
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    train_pool, test_pool = load_candidates()
    print(f"train candidates: {len(train_pool)}   test candidates: {len(test_pool)}")

    env = BBBOpeningEnv(train_pool, seed=0)
    s = env.reset()
    print(f"state dim = {s.shape[0]}, actions = {env.n_actions}")
    print("action grid:", [BBBOpeningEnv.action_label(a) for a in range(N_ACTIONS)])

    total = 0.0
    while True:
        s, r, done, info = env.step(4)        # constant medium/medium protocol
        total += r
        if done:
            break
    print(f"fixed-protocol sanity run -> return {total:.3f}, "
          f"delivered {info['delivered']:.2f}, damage {info['damage']:.3f}, "
          f"violation {info['safety_violation']}")
