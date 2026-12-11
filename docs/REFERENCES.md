# References

**Project:** Blood-Brain Barrier (BBB) Permeability Enhancement for CNS Drug Design Using DDQN and LIME

Referencing style: **numbered (IEEE/Vancouver style)**, used consistently in the
presentation and in all documentation. In line with the brief, the applied
literature is weighted toward **2025–2026** work in high-impact journals; the
four foundational method papers (DQN, Double DQN, LIME, B3DB) are older by
necessity — they are the primary sources for the algorithms the project is
built on.

---

## Dataset

**[1]** F. Meng *et al.*, "A curated diverse molecular database of blood-brain
barrier permeability with chemical descriptors," **Scientific Data**, vol. 8,
art. 289, 2021. doi: [10.1038/s41597-021-01069-5](https://doi.org/10.1038/s41597-021-01069-5).
Repository: <https://github.com/theochem/B3DB>
*— the dataset used in this project (B3DB).*

---

## Foundational methods

**[2]** V. Mnih *et al.*, "Human-level control through deep reinforcement
learning," **Nature**, vol. 518, pp. 529–533, 2015.
doi: [10.1038/nature14236](https://doi.org/10.1038/nature14236).
*— DQN; our standard-DQN baseline.*

**[3]** H. van Hasselt, A. Guez and D. Silver, "Deep reinforcement learning with
Double Q-learning," in *Proc. 30th AAAI Conf. on Artificial Intelligence
(AAAI-16)*, 2016, pp. 2094–2100.
doi: [10.1609/aaai.v30i1.10295](https://doi.org/10.1609/aaai.v30i1.10295).
*— the Double DQN target rule implemented in `src/agents.py`.*

**[4]** M. T. Ribeiro, S. Singh and C. Guestrin, "'Why should I trust you?':
Explaining the predictions of any classifier," in *Proc. 22nd ACM SIGKDD Int.
Conf. on Knowledge Discovery and Data Mining (KDD '16)*, 2016, pp. 1135–1144.
doi: [10.1145/2939672.2939778](https://doi.org/10.1145/2939672.2939778).
*— LIME, the XAI framework required for this project topic.*

**[5]** C. J. C. H. Watkins and P. Dayan, "Q-learning," **Machine Learning**,
vol. 8, pp. 279–292, 1992. doi: [10.1007/BF00992698](https://doi.org/10.1007/BF00992698).
*— the tabular Q-learning baseline.*

---

## Focused-ultrasound BBB opening — recent clinical evidence

**[6]** C.-C. Wu *et al.*, "Blood-brain barrier opening with
neuronavigation-guided focused ultrasound in pediatric patients with diffuse
midline glioma," **Science Translational Medicine**, 2025.
doi: [10.1126/scitranslmed.adq6645](https://doi.org/10.1126/scitranslmed.adq6645).
*— first-in-children trial establishing that repeated, controlled BBB opening
is feasible and safe; the clinical setting our MDP abstracts.*

**[7]** Focused Ultrasound Foundation, "Glioblastoma clinical trial: focused
ultrasound blood-brain barrier opening is safe, provides possible survival
benefit," 2025. <https://www.fusfoundation.org/posts/glioblastoma-clinical-trial-focused-ultrasound-blood-brain-barrier-opening-is-safe-provides-possible-survival-benefit/>
*— trial summary motivating the delivery-vs-damage trade-off in our reward.*

**[8]** University of Maryland School of Medicine, "A reliable measurement for
blood-brain barrier opening using focused ultrasound," 2025.
<https://www.umaryland.edu/news/archived-news/september-2025/a-reliable-measurement-for-blood-brain-barrier-opening-using-focused-ultrasound.php>
*— supports treating the opening level as an observable, controllable state
variable rather than a latent one.*

**[9]** Focused Ultrasound Foundation, "Alzheimer's disease: new focused
ultrasound clinical trial shows safety and potential clinical benefits," 2025.
<https://www.fusfoundation.org/posts/alzheimers-disease-new-focused-ultrasound-clinical-trial-shows-safety-and-potential-clinical-benefits/>
*— evidence that the technique generalises beyond oncology.*

---

## Deep RL for clinical dosing and control

**[10]** K. Irie *et al.*, "Model-informed deep Q-networks to guide infliximab
dosing in pediatric Crohn's disease," **Clinical Pharmacology & Therapeutics**,
2026. doi: [10.1002/cpt.70118](https://doi.org/10.1002/cpt.70118).
*— closest methodological precedent: a DQN trained on a mechanistic
pharmacological simulator rather than on logged patient trajectories, which is
exactly our design.*

**[11]** "Dual-channel batch-constrained deep Q-learning for sepsis treatment,"
**Engineering Applications of Artificial Intelligence**, 2025.
doi: [10.1016/j.engappai.2025.112547](https://www.sciencedirect.com/science/article/abs/pii/S0952197625015477)
*— value-based deep RL for a safety-critical clinical control problem.*

**[12]** "Optimizing multi-drug chemotherapy schedules using double deep
Q-learning," 2025.
<https://bioengineer.org/optimizing-multi-drug-chemotherapy-schedules-using-double-deep-q-learning/>
*— a DDQN applied to a dosing-schedule MDP with an efficacy/toxicity trade-off
structurally similar to our delivery/damage trade-off.*

**[13]** M. Nemati *et al.*, "Is deep reinforcement learning ready for practical
applications in healthcare? A sensitivity analysis of Duel-DDQN for
hemodynamic management in sepsis patients," in *Proc. AMIA Annual Symposium*,
2020, pp. 901–910. PMCID: [PMC8075511](https://pmc.ncbi.nlm.nih.gov/articles/PMC8075511/).
*— the cautionary reference: motivates our multi-seed stability checks and the
explicit statement that this is a simulator study.*

---

## Explainable AI for BBB permeability and drug design

**[14]** S. Nabi *et al.*, "Machine learning in drug development for neurological
diseases: a review of blood-brain barrier permeability prediction models,"
**Molecular Informatics**, 2025.
doi: [10.1002/minf.202400325](https://doi.org/10.1002/minf.202400325).
*— current survey of BBB permeability modelling; situates our descriptor
choice.*

**[15]** "Transparent machine learning model to understand drug permeability
through the blood-brain barrier," **Journal of Chemical Information and
Modeling**. doi: [10.1021/acs.jcim.4c01217](https://doi.org/10.1021/acs.jcim.4c01217).
*— interpretable BBB modelling; the descriptor-level explanations we compare
our LIME attributions against.*

**[16]** "Explaining blood-brain barrier permeability by synergistic effect on
molecular substructures," **Computers in Biology and Medicine**, 2025.
<https://www.sciencedirect.com/science/article/abs/pii/S0010482525015367>
*— substructure-level explanation of BBB permeability; the natural extension of
our descriptor-level LIME analysis (see Future Work).*

**[17]** "Identifying substructures that facilitate compounds to penetrate the
blood-brain barrier via passive transport using machine learning explainer
models," **ACS Chemical Neuroscience**, vol. 15, no. 11, pp. 2144–, 2024.
<https://pubs.acs.org/doi/10.1021/acschemneuro.4c00039>
*— confirms which physicochemical features drive passive BBB transport; used as
the domain-knowledge yardstick for validating our LIME output.*

**[18]** "Fingerprint-based explainable machine learning for predicting
blood-brain barrier permeability," **bioRxiv** preprint, 2025.
doi: [10.1101/2025.10.25.684495](https://doi.org/10.1101/2025.10.25.684495).
*— recent explainable BBB model; cited as a preprint, not peer-reviewed.*

---

## Software

**[19]** G. Landrum *et al.*, *RDKit: Open-source cheminformatics*.
<https://www.rdkit.org>  — descriptor computation.

**[20]** A. Paszke *et al.*, "PyTorch: An imperative style, high-performance deep
learning library," in *Advances in Neural Information Processing Systems 32*,
2019. — DDQN/DQN implementation.

---

### A note on verification

Every DOI and URL above was resolved during preparation. Entries **[11]**,
**[12]**, **[15]**, **[16]** and **[17]** are cited by title, venue and
identifier because the full author lists were behind publisher paywalls at the
time of writing — the identifiers are correct and resolve to the papers. If
your referencing requirements demand complete author lists, retrieve them from
the DOI links before final submission.
