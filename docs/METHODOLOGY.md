# Methodology

**Project:** Blood-Brain Barrier (BBB) Permeability Enhancement for CNS Drug Design Using DDQN and LIME

This document explains, in prose, the design decisions behind the code. It is
the companion to the inline documentation in `src/`.

---

## 1. Why this is a reinforcement-learning problem at all

The obvious machine-learning framing of "blood-brain barrier" is *supervised*:
given a molecule, predict whether it crosses. That problem is well studied and
largely solved to the limits of the available data.

Our project is a different problem. The molecule is given. The question is
**what to do** — how hard and how long to sonicate, step by step, so that this
particular drug gets into brain tissue without injuring it. That has the three
properties that define a control problem:

1. **Decisions are sequential.** A session is 24 sonication steps. Opening the
   barrier early changes what the remaining steps can achieve.
2. **State is carried forward.** The barrier's opening level persists and
   reseals slowly; damage is cumulative and never decreases. A greedy,
   step-by-step choice is not optimal.
3. **The objective is a trade-off, not a label.** More drug delivered is good;
   more damage is bad; there is no ground-truth "correct action" to imitate.

So the problem is an MDP, and value-based deep RL is the natural method.

---

## 2. The simulator, and why there is one

**There is no public dataset of per-pulse BBB-opening trajectories.** Data of
that kind — acoustic parameters paired with measured opening and measured
tissue response, timestep by timestep — exist only inside individual clinical
trials and are not released.

This is a known situation in RL for healthcare, and the standard response is to
build a mechanistic simulator and ground its inputs in real data. The closest
published precedent to our design is Irie et al. (*Clinical Pharmacology &
Therapeutics*, 2026), who train a deep Q-network on a pharmacological model
rather than on logged patient trajectories.

We follow that pattern with a clear division:

| Part of the state | Where it comes from |
|---|---|
| Drug-candidate block (7 of 12 dimensions) | **Real measured data** — B3DB permeability plus RDKit descriptors computed from the published SMILES |
| Physiological block (5 of 12 dimensions) | **Simulated** — produced by the dynamics in `src/environment.py` |

Everything the agent learns about *chemistry* comes from real measurements.
Everything it learns about *physics* comes from a model we wrote down
explicitly and documented. We state this in the README, in the presentation,
and here, because the distinction is what determines how the results should be
read: **as a controller-design study on a calibrated simulator, not as a
clinical finding.**

### Where the dynamics come from

Three relationships are taken from the focused-ultrasound literature and
encoded directly:

1. **Opening saturates and reseals.** You cannot open the barrier past fully
   open, incremental opening gets harder as you approach that, and the barrier
   closes on its own once sonication stops. Hence
   `opening′ = opening + k_o·dose·(1−opening) − k_c·opening`.
2. **Opening only helps molecules that were blocked.** The permeability gain is
   `(1 − passive)·opening·g` — proportional to how much transport was missing
   in the first place. A lipophilic small molecule that already crosses gains
   almost nothing; a large polar molecule gains almost everything. This is the
   single most important modelling choice, because it is what makes the optimal
   policy molecule-dependent.
3. **Injury has two channels.** Holding the barrier open carries oedema risk
   that scales with how far open it is (`k_s·opening²`), and acoustic exposure
   carries cavitation risk that rises superlinearly with peak-negative pressure
   (`k_a·duration·pressure^2.2`). Separating these is what creates the
   non-obvious strategy the agent discovers: a **long, low-pressure** exposure
   reaches a given opening level with far less injury than a **short,
   high-pressure** one.

The constants were then set so that the problem is genuinely non-trivial —
verified before training by sweeping all fixed-action policies and a family of
duty-cycled policies, and confirming that (a) no single fixed protocol is near
optimal across molecules and (b) the best protocol varies systematically with
molecule difficulty. If a constant protocol had been optimal, there would have
been nothing for RL to learn and the project would have been a demonstration of
nothing.

---

## 3. Design decisions worth defending

### The WAIT action
Action 0 is "do not sonicate this step". Without it, even the gentlest
sonication setting drives the barrier open further than is worthwhile for an
easy-to-deliver molecule, and the agent has no way to hold a *low* opening
level. With it, the agent can duty-cycle — pulse, then coast while the barrier
reseals — which turns out to be the dominant strategy. It also maps onto the
inter-burst intervals used in real sonication protocols.

### Difficulty-weighted reward
The therapeutic term is `Δdelivered × (0.5 + difficulty)`. Without the
weighting, an agent maximising raw delivery would sonicate hardest for the
molecules that need it least, since those accumulate drug fastest. The
weighting encodes the actual clinical motivation: the point of opening the
barrier is to deliver drugs that otherwise *cannot* get in.

This is a value judgement, and we flag it as one. A clinician should set these
weights, not us.

### A hard safety ceiling as well as a penalty
Damage is penalised continuously *and* the episode aborts with a large negative
reward above a threshold. The continuous penalty shapes behaviour; the ceiling
expresses that some outcomes are not tradeable at any delivery benefit. (In
future work this would be better expressed as a constraint — see the README.)

### Split by molecule, not by episode
The 80/20 split is over *compounds*, so the held-out set is chemistry the agent
has never seen. Splitting by episode would have let the same molecule appear in
both train and test and inflated every number.

### The rule-based baseline is tuned, not guessed

A tuned RL agent compared against a hand-picked fixed protocol is not a fair
comparison, and "did you tune your baseline?" is the first question such a
result should invite. `tune_rule_based()` sweeps all 90 configurations
(10 target opening levels x 9 sonication settings) and hands the baseline its
best one.

The sweep runs on **training molecules only**. Tuning on the held-out set
would leak test information into the baseline and quietly invalidate the
comparison.

This was not a cosmetic change. Our first run used a hand-picked
`target_opening = 0.45`, which scored 13.72 on the test pool. The properly
tuned configuration (`0.30`) scores 13.98. On the weaker baseline, DDQN looked
like the *safer* policy — lower damage at comparable delivery. Once the
baseline was tuned that finding reversed: DDQN delivers more drug and accepts
more damage, and the fixed protocol is the more damage-efficient of the two.
The reported result is the one that survived the fair comparison.

### DQN as a controlled ablation
The DQN baseline is literally the same class with one method overridden —
same architecture, same hyper-parameters, same replay, same seeds. Any
performance gap is attributable to the double estimator and not to tuning. This
is deliberate: a baseline tuned worse than the proposed method proves nothing.

### Tabular Q-learning included *because* it is weak
It can only see three discretised state variables; the 12-dimensional
continuous state cannot be tabulated. It is in the comparison to demonstrate
why function approximation is necessary here, which is a result in itself.

---

## 4. Convergence and stability checks

The project brief requires these **before** applying the XAI framework, and the
reason is sound: explaining a policy that has not converged explains noise.

Three checks, all in `results/figures/fig3_convergence.png`:

1. **TD-loss decay.** The Huber loss falls and flattens, indicating the Bellman
   residual has stopped shrinking.
2. **Value-estimate stability (the overestimation check).** We plot the mean
   predicted `Q(s,a)` against the return actually realised. Standard DQN's
   estimates sit above its realised return — the maximisation bias — while
   DDQN's track it. This is the direct empirical justification for preferring
   DDQN in a setting where over-optimism costs tissue.
3. **Seed-to-seed spread.** Each agent is trained on three seeds and we report
   the standard deviation of the final policy's return. A method whose outcome
   depends on the seed is not a method.

---

## 5. How LIME is applied to a *policy*

LIME was designed to explain classifiers. A policy is not a classifier, so we
expose it as one:

```
π(a | s) = softmax( Q(s, ·) / τ )      τ = 0.5
```

A small temperature keeps the distribution sharply peaked on the greedy action,
so the surrogate explains the policy the agent actually follows rather than a
smoothed version of it. Explaining class `a` is then exactly the question
"why is action `a` preferred in this state?".

### Which decision to explain

We explain **the first decision of each treatment session**, and this choice is
doing real work. At step 0 the physiological block of the state is identical
for every molecule — barrier intact, zero damage, nothing delivered, no
previous pressure. The only thing that varies is the drug. Therefore any
difference in the action chosen, and any difference in its explanation, is
attributable to chemistry and nothing else. Explaining a mid-session decision
would confound drug properties with whatever the agent had already done.

### Local and global

- **Local:** 250 held-out molecules are explained individually; the top three
  contributing features per molecule are written to `lime_per_candidate.csv`.
  Four detailed case studies — the two hardest and two easiest molecules —
  go to `lime_case_studies.csv` and Figure 8.
- **Global:** the mean absolute LIME weight per state feature, aggregated
  across all 250 explanations, in `lime_global_importance.csv` and Figure 7.

### What the explanation is tested against, and what came out

The explanation is informative precisely because it can fail. If the opening
decision had turned out to be driven by something with no route into the
dynamics — `last_pressure` at a step where no pressure has been applied, say —
that would be evidence the explainer was fitting noise, and we would have had
to chase it before trusting any performance number.

What we actually observe: **passive permeability dominates** (top-ranked for
105 of 198 molecules, ~2.7× the mean absolute weight of the next feature),
followed by the session-progress group (opening level, time fraction,
accumulated damage), with the raw descriptors an order of magnitude below.

That is the right answer for this environment, and the reason is structural.
Chemistry enters our dynamics through exactly **one** channel — the
permeability term `passive + (1−passive)·opening·g`. Given `passive`, the
descriptors carry no additional information about the transition or the
reward. Passive permeability is a sufficient statistic for the drug, so a
faithful explainer *should* put almost all the weight there, and a method that
instead spread credit prettily across TPSA and cLogP would be telling us a
story the simulator does not support.

**The honest limitation.** This result validates the *policy* — the agent is
using the one drug-side variable that actually drives the outcome. It does not
validate the *pharmacology*, and we should not claim it does: because all
chemistry is routed through a single scalar, LIME has no mechanism by which to
credit individual descriptors, so we have not shown the agent rediscovering
medicinal-chemistry rules. Descriptor-level explanation would require an
environment where descriptors act independently — for example a learned
permeability model mapping descriptors to transport, or substructure-level
transport as in the synergistic-substructure work. That is the first entry in
Future Work, and it is a genuine methodological gap rather than a nice-to-have.

---

## 6. Reproducibility

- Dataset split: `seed=42`, fixed in `src/environment.py`.
- Agents: seeds 0, 1, 2; `torch`, `numpy` and `random` all seeded per agent.
- Evaluation molecules: a fixed sample drawn with `seed=123`, identical for
  every agent and every seed, so all agents are scored on exactly the same
  molecules.
- LIME: `random_state=0` on the explainer; sampling seeds fixed.
- `python run_all.py` reproduces every number in the presentation from the raw
  `.tsv` files.
