# Blood-Brain Barrier (BBB) Permeability Enhancement for CNS Drug Design Using DDQN and LIME

![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white) ![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?style=flat-square&logo=pytorch&logoColor=white) ![RDKit](https://img.shields.io/badge/RDKit-0B6E4F?style=flat-square) ![LIME](https://img.shields.io/badge/LIME-6A5ACD?style=flat-square) ![Reinforcement Learning-DDQN](https://img.shields.io/badge/Reinforcement%20Learning--DDQN-8A2BE2?style=flat-square) ![License: MIT](https://img.shields.io/badge/License-MIT-green?style=flat-square)

**Project 5 — Reinforcement Learning & Explainable AI**

**Author:** Youssef Tamer Faisal

---

## In one paragraph

Most drugs that would work on the brain never reach it — the blood-brain
barrier stops them. Focused ultrasound can open the barrier briefly, but the
exposure settings are chosen today from a fixed protocol table rather than from
the drug being delivered. We formulate that choice as a Markov Decision Process,
train a **Double DQN (DDQN)** to pick a per-molecule sonication schedule that
maximises drug delivered while penalising cumulative tissue damage, and use
**LIME** to explain, candidate by candidate, why the agent chose what it chose.
Drug candidates come from **B3DB**, a peer-reviewed database of 7,807 compounds
with measured blood-brain barrier permeability.

---

## Project folder contents

```
BBB_DDQN_LIME/
├── README.md                     ← you are here
├── requirements.txt
├── run_all.py                    ← runs the entire pipeline end to end

│
├── data/
│   ├── DATASET.md                ← dataset source, justification, reliability
│   ├── B3DB_classification.tsv   ← raw dataset (7,807 compounds)
│   ├── B3DB_regression.tsv       ← raw dataset (1,058 compounds, logBB)
│   └── processed/
│       └── bbb_candidates.csv    ← cleaned feature table used by the agent
│
├── src/
│   ├── data_prep.py              ← 1. B3DB → RDKit descriptors → clean table
│   ├── environment.py            ← 2. the MDP (S, A, R, S′) and simulator
│   ├── agents.py                 ← 3. DDQN, DQN, Tabular-Q, rule-based, random
│   ├── train.py                  ← 4. training, 3 seeds, held-out evaluation
│   ├── lime_explain.py           ← 5. LIME explanations of the policy
│   ├── figures.py                ← 6. all report/presentation figures
│   ├── deck_data.py              ← 7a. headline numbers → deck_data.json
│   └── build_deck.js             ← 7b. builds the .pptx from those numbers
│
├── results/
│   ├── summary.csv               ← held-out results table
│   ├── rule_based_tuning.csv     ← the 90-config baseline sweep
│   ├── evaluation.csv            ← per-episode test metrics
│   ├── training_curves.csv       ← per-episode training returns
│   ├── diagnostics.csv           ← TD loss / Q-value traces
│   ├── trajectories.csv          ← step-by-step traces of the trained policy
│   ├── lime_*.csv                ← global, per-candidate, case-study LIME output
│   ├── ddqn_agent.pt             ← trained DDQN weights
│   └── figures/                  ← fig1 … fig8 (.png)
│
└── docs/
    ├── REFERENCES.md             ← full reference list (IEEE numbered)
    └── METHODOLOGY.md            ← MDP spec and design decisions in prose
```

---

## How to run

```bash
pip install -r requirements.txt
python run_all.py
```

`run_all.py` executes data preparation → training → LIME → figures. Expect
roughly 25–40 minutes on a laptop CPU; training dominates. Every step can also
be run on its own from inside `src/`.

To rebuild the presentation after a run:

```bash
python src/deck_data.py && node src/build_deck.js
```

All randomness is seeded (dataset split `seed=42`; agents trained on seeds
0, 1, 2), so re-running reproduces the reported numbers.

---

## 1. Dataset

Full justification, reliability evidence and feature documentation:
**[`data/DATASET.md`](data/DATASET.md)**.

In short: **B3DB**, published in *Scientific Data* 8:289 (2021),
doi:[10.1038/s41597-021-01069-5](https://doi.org/10.1038/s41597-021-01069-5),
repository <https://github.com/theochem/B3DB>. Both raw files ship inside
`data/`, so the project runs offline.

- **7,807 raw compounds → 7,619 after cleaning**; 63.9 % BBB+, 992 with a
  measured numeric `logBB`.
- **8 RDKit descriptors** per molecule (MolWt, cLogP, TPSA, HBD, HBA,
  rotatable bonds, aromatic rings, FractionCSP3) plus a derived
  `passive_permeability`.
- **The RL pool is the 992 compounds with a measured `logBB`.** For the rest,
  B3DB gives only a binary label, which would have to be imputed with a class
  mean — leaving ~87 % of the pool sharing one of two difficulty values and
  making any "the policy adapts to difficulty" claim an artefact of two
  clusters. Restricting to measured compounds costs pool size and buys a real
  continuum: the held-out set has **115 distinct difficulty values across 198
  molecules**.
- **Split 80/20 by molecule** — 794 train / 198 held out, each held-out
  molecule evaluated exactly once. Every reported number is on chemistry the
  agent never saw.

**Why it is relevant:** the agent's whole job is to open the barrier *by the
right amount for this particular drug*. B3DB supplies the per-molecule
difficulty signal that makes "the right amount" well-defined, and supplies it
as measured data rather than as an assumption.

---

## 2. Problem statement

Roughly 98 % of small-molecule drugs do not cross an intact blood-brain
barrier. Focused ultrasound with microbubbles can open it transiently, and 2025
trials in paediatric diffuse midline glioma, glioblastoma and Alzheimer's
disease have shown this is feasible and safe. But:

1. **The window is narrow.** Between "enough drug gets through" and "the tissue
   is injured" there is little room, and the margin moves from drug to drug.
2. **The exposure is not personalised.** A molecule that already crosses
   freely receives the same protocol as one that cannot cross at all — so some
   patients absorb injury risk for a benefit they were never going to get.
3. **Damage is cumulative.** The controller has to reason over a whole session,
   not a single pulse. That is a sequential decision problem.
4. **A black box is not deployable.** Any controller that gets near a patient
   must be inspectable.

---

## 3. MDP formulation

Defined in code in `src/environment.py`, documented in prose in
[`docs/METHODOLOGY.md`](docs/METHODOLOGY.md).

| Component | Specification |
|---|---|
| **State** `S ⊂ ℝ¹²` | **Drug block** (static per episode, from B3DB + RDKit): MolWt, cLogP, TPSA, HBD, HBA, rotatable bonds, passive permeability. **Physiological block** (dynamic): barrier opening level, cumulative damage, cumulative drug delivered, time fraction, previous pressure. |
| **Action** `A = {0…9}` | `0` = WAIT (no sonication; the barrier reseals). `1…9` = a 3×3 grid of pressure ∈ {0.25, 0.50, 0.75} × duration ∈ {0.25, 0.50, 1.00}. |
| **Transition** `S′` | `opening′ = opening + k_o·dose·(1−opening) − k_c·opening` (saturating opening with spontaneous resealing); `perm = passive + (1−passive)·opening′·g`; `damage′ = damage + k_s·opening′² + k_a·duration·pressure^2.2` — two injury channels, oedema from sustained opening and cavitation from peak pressure. |
| **Reward** `R` | `+ Δdelivered × (0.5 + difficulty) − 11.0 × Δdamage − small exposure cost`, `− 10.0` if damage exceeds the safety ceiling (session aborted), `+ 1.0` for finishing safely. |
| **Termination** | Damage > 1.0 (aborted), or 24 sonication steps elapsed. |

The therapeutic term is weighted by `difficulty = 1 − passive_permeability`, so
successfully delivering a drug that *cannot* normally cross is worth more than
boosting one that already does. That weighting is what makes personalisation
the optimal behaviour rather than an incidental one.

---

## 4. Proposed approach

**Proposed model — DDQN.** The online network selects the greedy next action
and the target network values it:

```
DQN   y = r + γ · max_a′ Q_target(s′, a′)
DDQN  y = r + γ · Q_target( s′, argmax_a′ Q_online(s′, a′) )
```

That decoupling removes the maximisation bias of standard DQN. It matters here
for a physical reason, not just a statistical one: an over-optimistic Q-value
for an aggressive sonication setting converts directly into excess simulated
tissue damage.

**Architecture.** MLP 12 → 128 → 128 → 10, ReLU; Adam (lr 5e-4); γ = 0.99;
Huber loss; batch 64; uniform replay 100 k; target sync every 250 updates;
ε annealed 1.0 → 0.05 over 60 % of training. 2,500 episodes × 3 seeds.

**Baselines** (required deliverable):

| Baseline | What it is |
|---|---|
| **Standard DQN** | Identical code and hyper-parameters; only the target rule differs, so any gap is attributable to the double estimator. |
| **Tabular Q-learning** | Q-table over a 6-bin discretisation of (passive permeability, opening, damage). Included to show why function approximation is needed. |
| **Rule-based controller** | Fixed clinical-style protocol: sonicate until a target opening is reached, then stop and let it reseal. Same information, one rule for every molecule. **Its two hyper-parameters are tuned by a 90-configuration sweep on training molecules**, so the comparison is fair. |
| **Random policy** | Uniform action selection — the performance floor. |

**Convergence and stability checks**, performed *before* applying LIME as the
brief requires: TD-loss decay, mean-Q trajectory against realised return (the
overestimation check), and seed-to-seed spread of the final policy. See
`results/figures/fig3_convergence.png`.

---

## 5. Results

All figures are means over **all 198 held-out molecules x 3 seeds**.

| Agent | Mean return | sd | Drug delivered | Final damage | Safety violations |
|---|---|---|---|---|---|
| **DDQN** (proposed) | 14.639 | 0.462 | 17.45 | 0.221 | 0.0 % |
| DQN | 14.509 | 0.495 | 17.03 | 0.192 | 0.0 % |
| Rule-based (tuned) | 13.975 | 1.083 | 16.49 | 0.150 | 0.0 % |
| Tabular-Q | 12.978 | 1.303 | 19.08 | 0.507 | 0.0 % |
| Random | 4.550 | 7.137 | 20.20 | 0.945 | 42.6 % |

### The baseline is tuned, not guessed

A tuned RL agent compared against a hand-picked fixed protocol is not a fair
fight. `tune_rule_based()` therefore sweeps all **90 configurations**
(10 target opening levels x 9 sonication settings) and gives the baseline its
best one — swept on **training molecules only**, so no test information leaks
into it. The selected configuration is `target_opening=0.30`, low-pressure /
medium-duration, and it is recomputed on every run rather than hard-coded.

This matters: our first run used a hand-picked `target_opening=0.45`, which
scored 13.72 and made DDQN look like the *safer* policy. With the baseline
tuned properly that conclusion disappeared. The result below is the honest one.

### What the numbers say

- **DDQN beats the tuned fixed protocol by 4.7 %**, winning on
  **71.0 %** of unseen molecules.
- **It is the better net policy, not the safer one.** It delivers
  5.8 % more drug while accepting
  46.8 % more damage, which nets a higher reward under our
  weights. Per unit of damage the fixed protocol is actually *more* efficient
  (109.7 vs 79.1 units of drug per unit of damage).
  We state this plainly rather than claiming a safety win we do not have.
- **The advantage is concentrated at the extremes**, which is the real
  personalisation result:

  | Difficulty quartile | DDQN advantage | DDQN wins on |
  |---|---|---|
  | easiest | **+0.97** | 100 % of molecules |
  | easy | +0.12 | 71 % |
  | hard | **-0.12** | 12 % — *the fixed protocol wins here* |
  | hardest | **+1.60** | 100 % |

  A single fixed protocol is a compromise, and tuning places that compromise
  wherever it does best on average — the middle of the difficulty range. So it
  competes there, and even wins the third quartile. The learned policy wins
  decisively at both ends, which is exactly where one-size-fits-all is worst.
  This is a more credible claim than "our method wins everywhere", and it gives
  a direct answer to *where does this not help?*
- **Personalisation is measurable**: r = 0.988 between a molecule's
  delivery difficulty and the barrier opening the agent drives it to, across
  115 distinct difficulty values. The duty cycle shows the same thing —
  the DDQN spends ~95 % of the session not sonicating for the easiest molecules
  and ~13 % for the hardest, while the fixed protocol sits flat by construction.
- **DDQN vs DQN is a narrow, honest win** (+0.9 %). Neither agent
  overestimates its values on this MDP, so we do *not* claim a demonstrated
  maximisation-bias advantage.
- **Tabular Q-learning underperforms the hand-written rule** (12.98 vs
  13.98) — it sees only three discretised state variables, which is
  the point: this problem needs function approximation.
- **Random breaches the safety ceiling in 42.6 % of sessions** while
  delivering the most drug of any policy — the clearest statement that delivery
  alone is not the objective.

Figures in `results/figures/`:

| Figure | Shows |
|---|---|
| `fig0_pipeline.png` | End-to-end project pipeline, stage by stage |
| `fig1_dataset_overview.png` | B3DB composition and CNS chemical space |
| `fig2_learning_curves.png` | DDQN vs DQN vs Tabular-Q, mean ± 1 sd over 3 seeds |
| `fig3_convergence.png` | TD loss, value-estimate stability, seed spread |
| `fig4_heldout_performance.png` | Return, delivery, damage, safety violations |
| `fig5_policy_adaptation.png` | Personalisation, duty cycle, and where the policy wins |
| `fig6_trajectories.png` | Two example treatment sessions |
| `fig7_lime_global.png` | Global LIME feature importance |
| `fig8_lime_cases.png` | Local LIME explanations for four drug candidates |

---

## 6. XAI integration — LIME

LIME explains classifiers, so the policy is exposed as one:
`π(a|s) = softmax(Q(s,·)/τ)` with `τ = 0.5`, which stays sharply peaked on the
greedy action. Explaining class `a` is then exactly explaining *why action `a`
is preferred in this state*.

We explain **the first decision of each session**. At that moment the
physiological state is identical for every molecule — barrier intact, no
damage, nothing delivered — so any difference in the chosen action, and in its
explanation, must come from the molecule's own chemistry. 250 held-out
molecules are explained individually and then aggregated for a global view.

### What LIME found — and what it actually means

Across 198 held-out molecules, **passive permeability dominates**: it is the
top-ranked driver for 105 of them and carries roughly 2.7× the mean absolute
weight of the next feature. The second tier is the session-progress group —
opening level, time fraction, accumulated damage — which is what tells the
agent how much room it has left. The raw descriptors (TPSA, H-bond donors,
molecular weight, cLogP) sit an order of magnitude lower.

**This is the correct answer, and it is worth being precise about why.** In our
environment, chemistry enters the dynamics through exactly one channel — the
permeability term in the transport equation. Passive permeability is therefore
a *sufficient statistic* for the drug, and the descriptors are redundant given
it. LIME recovering that is real evidence: the explainer is reporting the
policy's actual causal structure rather than a plausible-sounding story built
from whatever features happened to be in the state vector.

**It is also a limitation we own.** Because the simulator routes all chemistry
through a single scalar, LIME *cannot* credit TPSA or cLogP directly. So this
analysis validates **the policy**, not the pharmacology — we did not, and on
this environment could not, show the agent rediscovering medicinal-chemistry
rules. Making descriptor-level explanations meaningful needs an environment in
which descriptors act on the dynamics independently (a learned permeability
model, or substructure-level transport). That is the first item in Future Work.

Outputs: `results/lime_global_importance.csv`, `lime_per_candidate.csv`,
`lime_case_studies.csv`.

---

## 7. Limitations — stated plainly

The physiological dynamics are a **mechanistic simulator**, not logged patient
data. No public dataset of per-pulse BBB-opening trajectories exists; such data
live inside individual clinical trials. We therefore follow the standard
RL-for-healthcare pattern (cf. Irie et al., *Clin. Pharmacol. Ther.* 2026): the
**drug-side of every state is real B3DB measurement**, and the physics side is
a documented model whose constants are calibrated from the focused-ultrasound
literature. All constants and their justification are in `src/environment.py`.

**These are controller-design results on a calibrated simulator, not clinical
results.** The reward weights also encode a value judgement about delivery
versus damage that a clinician, not us, should set.

---

## 8. Future work

1. **Calibrate on real dose-response data** and re-run the whole comparison.
2. **Substructure-level explanations** — move from 8 descriptors to molecular
   fingerprints so explanations name chemical groups, not scalar properties.
3. **Continuous, constrained control** — actor-critic under explicit safety
   constraints, so the ceiling is a constraint rather than a penalty.
4. **Richer physiology** — inter-patient variability, microbubble
   pharmacokinetics, cavitation-feedback signals.
5. **Compare XAI methods** — SHAP and counterfactuals alongside LIME;
   disagreement between explainers is itself diagnostic.
6. **Offline RL** on logged trial data, removing the simulator entirely.

---

## References

Full list with DOIs: **[`docs/REFERENCES.md`](docs/REFERENCES.md)**.

## Author

**Youssef Tamer Faisal** — AI & Data Science, AASTMT
[LinkedIn](https://www.linkedin.com/in/youssef-tamer-812b162b5/) · [GitHub](https://github.com/Yousseftamer215)

## License

Released under the [MIT License](LICENSE).
