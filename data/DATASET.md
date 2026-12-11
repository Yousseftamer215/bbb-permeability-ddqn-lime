# Dataset Documentation

**Project:** Blood-Brain Barrier (BBB) Permeability Enhancement for CNS Drug Design Using DDQN and LIME

This file answers the three dataset questions required by the submission brief:
why this dataset, is it trustworthy, and what is in it.

---

## 1. Which dataset, and where it comes from

**B3DB — the Blood-Brain Barrier Database.**

| | |
|---|---|
| Source publication | *A curated diverse molecular database of blood-brain barrier permeability with chemical descriptors*, **Scientific Data** 8, 289 (2021) |
| DOI | https://doi.org/10.1038/s41597-021-01069-5 |
| Repository | https://github.com/theochem/B3DB |
| Files used | `B3DB_classification.tsv` (7,807 compounds, BBB+/BBB− label) and `B3DB_regression.tsv` (1,058 compounds, numeric logBB) |
| Licence | Open, publicly redistributable; both files are included in this folder |

Both raw files are shipped inside `data/` so the project runs offline. The
direct download links are:

```
https://raw.githubusercontent.com/theochem/B3DB/main/B3DB/B3DB_classification.tsv
https://raw.githubusercontent.com/theochem/B3DB/main/B3DB/B3DB_regression.tsv
```

---

## 2. Why this dataset was selected, and how it is relevant to the project

Our project controls **transient BBB opening** so that a CNS drug candidate can
reach brain tissue. To do that, the agent must know *how hard each molecule is
to deliver in the first place* — a molecule that already crosses the intact
barrier gains nothing from opening it, while a large polar molecule gains
everything. That per-molecule difficulty is exactly what B3DB measures.

Concretely, B3DB gives us three things the project needs:

1. **A real difficulty signal.** The curated `logBB` values (and the BBB+/BBB−
   labels) become the `passive_permeability` term in the RL state — the
   permeability of the molecule across an *intact* barrier. This is the
   quantity the agent is trying to augment, so it has to be real data rather
   than a guess.
2. **A real, diverse candidate pool.** 7,619 usable compounds after cleaning,
   spanning approved CNS drugs, chemotherapeutics, antibiotics and research
   compounds. Each episode samples one of them, so the policy is trained and
   tested across genuine chemical diversity rather than a toy distribution.
3. **Interpretable features for the XAI stage.** From each SMILES string we
   compute eight standard medicinal-chemistry descriptors with RDKit. These are
   properties a chemist already reasons with, which is what makes the LIME
   explanations in Step 5 actually meaningful — "the agent chose a longer
   exposure *because TPSA is high and cLogP is low*" is a statement a
   pharmacologist can check against domain knowledge.

**One point of honesty, stated up front.** B3DB describes molecules, not
focused-ultrasound treatment sessions. No public dataset of per-pulse BBB
opening trajectories exists — such data live inside individual clinical trials.
We therefore follow standard RL-for-healthcare practice: a mechanistic
simulator supplies the physiological dynamics, and the *drug-side* of every
state is taken directly from real B3DB measurements. The simulator's structure
and all of its constants are documented in `src/environment.py`. Results should
be read as a controller-design study on a calibrated simulator, not as a
clinical result.

---

## 3. Is the dataset verified, reliable and trustworthy?

Yes, and the evidence is specific:

* **Peer-reviewed.** B3DB was published in *Scientific Data* (Nature Portfolio),
  a journal dedicated to peer-reviewed dataset descriptors. The curation
  protocol itself was reviewed, not just the numbers.
* **Aggregated from 50+ primary sources, not scraped.** B3DB is a
  consolidation of published BBB datasets. Every record carries a `reference`
  field pointing back to the primary study it came from, so any individual
  value is traceable.
* **Conflicts were resolved rather than ignored.** Where different sources
  disagreed about the same compound, the curators applied documented rules and
  flagged the entries; contradictory records are grouped and commented in the
  file rather than silently averaged.
* **Chemically standardised.** Structures are provided as both SMILES and
  InChI with PubChem CIDs, so identity is machine-verifiable. In our own
  pipeline, 7,805 of 7,807 SMILES strings parsed cleanly under RDKit
  (99.97%) — an independent check that the structures are well-formed.
* **Widely reused.** B3DB is a standard benchmark in the BBB-prediction
  literature and is mirrored on PyPI (`qc-B3DB`) and Hugging Face Datasets,
  which means its contents have been exercised by many independent groups.
* **Known limitation, declared.** Like every BBB dataset it inherits the
  literature's bias toward compounds people bothered to measure, so BBB+ is
  over-represented (63.9% of our cleaned set). We do not train a classifier on
  this label, so the imbalance does not bias a prediction metric; it only means
  the candidate pool contains more easy molecules than hard ones, which we
  report alongside the results.

---

## 4. What is in it — size, features, target

### Raw
| File | Rows | Key columns |
|---|---|---|
| `B3DB_classification.tsv` | 7,807 | `SMILES`, `BBB+/BBB-`, `logBB`, `compound_name`, `CID`, `reference` |
| `B3DB_regression.tsv` | 1,058 | `SMILES`, `logBB`, `compound_name`, `CID`, `reference` |

### After our preparation (`data/processed/bbb_candidates.csv`)
**7,619 compounds** — 4,868 BBB+ (63.9%) and 2,751 BBB− ; 992 carry a measured
numeric `logBB`.

Cleaning applied (see `src/data_prep.py`): drop unparsable SMILES, drop
duplicate structures, restrict to 100–900 Da (removes salt fragments and
biologic-sized entries, keeping the range where small-molecule CNS design and
focused-ultrasound opening are actually studied), drop non-finite descriptors.

**Eight RDKit descriptors** (computed, not taken on trust from the file):

| Feature | Meaning | Mean | Min | Max |
|---|---|---|---|---|
| `MolWt` | molecular weight (Da) | 377.18 | 100.08 | 887.12 |
| `MolLogP` | Crippen lipophilicity | 2.39 | −8.90 | 12.61 |
| `TPSA` | topological polar surface area (Å²) | 83.72 | 0.00 | 353.11 |
| `NumHDonors` | H-bond donors | 1.90 | 0 | 15 |
| `NumHAcceptors` | H-bond acceptors | 5.16 | 0 | 19 |
| `NumRotatableBonds` | flexibility | 4.64 | 0 | 32 |
| `NumAromaticRings` | aromatic rings | 1.32 | 0 | 7 |
| `FractionCSP3` | saturation / 3-D character | 0.50 | 0.00 | 1.00 |

**Derived columns**

| Column | How it is built |
|---|---|
| `passive_permeability` | `logBB` min–max scaled over the 1st–99th percentile and clipped to [0.01, 0.99]; compounds with only a binary label are imputed with their class mean |
| `cns_difficulty` | `1 − passive_permeability` |
| `has_measured_logBB` | 1 if a curated numeric `logBB` existed |

### Target variable
This is a **control** problem, not a supervised one, so there is no single
target column. The dataset's `logBB` / `BBB+/BBB−` label enters the MDP as the
`passive_permeability` **state feature**, and the quantity being optimised is
the environment's return — cumulative drug delivered, penalised by cumulative
tissue damage. The supervised-style label is an *input* to the agent, not a
thing the agent predicts.

### The RL candidate pool: measured compounds only

The reinforcement-learning agent is trained on the **992 compounds that carry a
curated numeric `logBB`**, not on all 7,619.

This is a deliberate restriction and it matters. For the other 6,627 compounds
B3DB supplies only a binary BBB+/BBB− label, which `data_prep.py` converts to a
permeability by assigning the mean of its class. If those compounds were used,
roughly 87% of the pool would share one of just **two** difficulty values — so
our central claim, that the policy adapts to a molecule's delivery difficulty,
would be a correlation driven by two clusters rather than by a real continuum.
We tested this directly: on the imputed pool the difficulty axis collapses into
two stripes, which is visible in the scatter and makes the correlation
uninterpretable.

Restricting to measured compounds costs pool size and buys a genuinely
continuous, genuinely measured difficulty signal. The held-out set contains
**115 distinct difficulty values across 198 molecules**, so the personalisation
result rests on a real continuum.

The full 7,619-compound table is still what the dataset analysis and Figure 1
describe, and it remains in `bbb_candidates.csv`; the filter is applied in
`load_candidates(measured_only=True)` and can be switched off to reproduce the
imputed-pool behaviour.

### Train / test split
A fixed 80/20 split **by molecule** (`seed=42`, in `src/environment.py`):
**794 training candidates and 198 held-out candidates.** Splitting by molecule
rather than by episode means the held-out set is chemistry the agent has never
seen; every reported number is an evaluation on all 198 unseen molecules, each
visited exactly once.
