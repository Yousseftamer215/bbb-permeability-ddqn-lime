"""
================================================================================
 STEP 1 - DATASET PREPARATION
================================================================================
 Project : Blood-Brain Barrier (BBB) Permeability Enhancement for CNS Drug
           Design Using DDQN and LIME
 Purpose : Load the B3DB blood-brain barrier database, compute interpretable
           physicochemical descriptors with RDKit, and export a clean feature
           table that is used to instantiate the reinforcement-learning
           environment (each molecule becomes one RL "drug candidate").

 Dataset : B3DB (Blood-Brain Barrier Database)
           Meng, F. et al. "A curated diverse molecular database of blood-brain
           barrier permeability with chemical descriptors."
           Scientific Data 8, 289 (2021).  https://doi.org/10.1038/s41597-021-01069-5
           Repository: https://github.com/theochem/B3DB
           - B3DB_classification.tsv : 7,807 compounds, binary BBB+/BBB- label
           - B3DB_regression.tsv     : 1,058 compounds, numeric logBB value

 Output  : data/processed/bbb_candidates.csv
================================================================================
"""

from __future__ import annotations

import os
import warnings

import numpy as np
import pandas as pd
from rdkit import Chem, RDLogger
from rdkit.Chem import Crippen, Descriptors, rdMolDescriptors

warnings.filterwarnings("ignore")
RDLogger.DisableLog("rdApp.*")          # silence RDKit parse warnings

# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RAW_DIR = os.path.join(ROOT, "data")
OUT_DIR = os.path.join(ROOT, "data", "processed")
os.makedirs(OUT_DIR, exist_ok=True)

CLASSIFICATION_FILE = os.path.join(RAW_DIR, "B3DB_classification.tsv")
REGRESSION_FILE = os.path.join(RAW_DIR, "B3DB_regression.tsv")
OUTPUT_FILE = os.path.join(OUT_DIR, "bbb_candidates.csv")

# The eight physicochemical descriptors used as the *static* part of the RL
# state vector.  All eight are standard, human-readable medicinal-chemistry
# properties, which is exactly what makes the later LIME explanations
# meaningful to a chemist.
DESCRIPTOR_NAMES = [
    "MolWt",            # molecular weight (Da)
    "MolLogP",          # Crippen octanol/water partition coefficient
    "TPSA",             # topological polar surface area (A^2)
    "NumHDonors",       # hydrogen-bond donors
    "NumHAcceptors",    # hydrogen-bond acceptors
    "NumRotatableBonds",
    "NumAromaticRings",
    "FractionCSP3",     # 3-D character / saturation
]


# --------------------------------------------------------------------------- #
# 1. Loading
# --------------------------------------------------------------------------- #
def load_b3db() -> pd.DataFrame:
    """Read both B3DB tables and merge the numeric logBB where it exists."""
    clf = pd.read_csv(CLASSIFICATION_FILE, sep="\t", low_memory=False)
    reg = pd.read_csv(REGRESSION_FILE, sep="\t", low_memory=False)

    clf = clf[["compound_name", "SMILES", "BBB+/BBB-", "logBB"]].copy()
    reg = reg[["SMILES", "logBB"]].rename(columns={"logBB": "logBB_reg"})

    # Prefer the curated regression logBB when the same SMILES appears in both.
    merged = clf.merge(reg.drop_duplicates(subset="SMILES"), on="SMILES", how="left")
    merged["logBB"] = merged["logBB_reg"].combine_first(merged["logBB"])
    merged = merged.drop(columns=["logBB_reg"])

    merged["bbb_label"] = (merged["BBB+/BBB-"] == "BBB+").astype(int)
    return merged


# --------------------------------------------------------------------------- #
# 2. Descriptor computation
# --------------------------------------------------------------------------- #
def compute_descriptors(smiles: str) -> dict | None:
    """Return the eight RDKit descriptors for one SMILES string, or None."""
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    try:
        return {
            "MolWt": Descriptors.MolWt(mol),
            "MolLogP": Crippen.MolLogP(mol),
            "TPSA": rdMolDescriptors.CalcTPSA(mol),
            "NumHDonors": rdMolDescriptors.CalcNumHBD(mol),
            "NumHAcceptors": rdMolDescriptors.CalcNumHBA(mol),
            "NumRotatableBonds": rdMolDescriptors.CalcNumRotatableBonds(mol),
            "NumAromaticRings": rdMolDescriptors.CalcNumAromaticRings(mol),
            "FractionCSP3": rdMolDescriptors.CalcFractionCSP3(mol),
        }
    except Exception:
        return None


def build_feature_table(df: pd.DataFrame) -> pd.DataFrame:
    """Attach descriptors to every parsable molecule and drop failures."""
    records = []
    for row in df.itertuples(index=False):
        desc = compute_descriptors(row.SMILES)
        if desc is None:
            continue
        desc.update(
            compound_name=row.compound_name,
            SMILES=row.SMILES,
            bbb_label=row.bbb_label,
            logBB=row.logBB,
        )
        records.append(desc)
    return pd.DataFrame.from_records(records)


# --------------------------------------------------------------------------- #
# 3. Cleaning / filtering
# --------------------------------------------------------------------------- #
def clean(df: pd.DataFrame) -> pd.DataFrame:
    """
    Remove duplicates and chemically implausible outliers.

    The molecular-weight window (100-900 Da) keeps the dataset inside the range
    where small-molecule CNS drug design and focused-ultrasound BBB opening are
    actually studied; it removes salts/fragments at the low end and large
    biologics-like entries at the high end.
    """
    before = len(df)
    df = df.drop_duplicates(subset="SMILES").copy()
    df = df[(df["MolWt"] >= 100) & (df["MolWt"] <= 900)]
    df = df[df[DESCRIPTOR_NAMES].notna().all(axis=1)]
    df = df[np.isfinite(df[DESCRIPTOR_NAMES]).all(axis=1)]
    print(f"   cleaning: {before} -> {len(df)} compounds")
    return df.reset_index(drop=True)


def add_derived_columns(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add the two columns the RL environment needs beyond raw descriptors.

    passive_permeability
        A normalised [0, 1] proxy for how well the molecule crosses an INTACT
        barrier.  Where a curated logBB exists we use it directly (min-max
        scaled over the observed range); otherwise we fall back to the binary
        BBB+/BBB- label mapped to the mean passive permeability of its class.
        This is the quantity the RL agent is trying to *augment* by transiently
        opening the barrier.

    cns_difficulty
        1 - passive_permeability.  Pre-computed for readability: molecules with
        high difficulty are exactly those for which BBB opening has clinical
        value, and the reward function weights them accordingly.
    """
    lo, hi = df["logBB"].quantile(0.01), df["logBB"].quantile(0.99)
    scaled = ((df["logBB"] - lo) / (hi - lo)).clip(0, 1)

    # class means used to impute molecules that only have a binary label
    pos_mean = scaled[df["bbb_label"] == 1].mean()
    neg_mean = scaled[df["bbb_label"] == 0].mean()
    fallback = df["bbb_label"].map({1: pos_mean, 0: neg_mean})

    df["passive_permeability"] = scaled.fillna(fallback).clip(0.01, 0.99)
    df["cns_difficulty"] = 1.0 - df["passive_permeability"]
    df["has_measured_logBB"] = df["logBB"].notna().astype(int)
    return df


# --------------------------------------------------------------------------- #
# 4. Entry point
# --------------------------------------------------------------------------- #
def main() -> pd.DataFrame:
    print("=" * 70)
    print("STEP 1  |  Dataset preparation  (B3DB -> RL candidate pool)")
    print("=" * 70)

    print("-> loading B3DB classification + regression tables ...")
    raw = load_b3db()
    print(f"   raw records: {len(raw)}")

    print("-> computing RDKit physicochemical descriptors ...")
    feat = build_feature_table(raw)
    print(f"   parsed molecules: {len(feat)}")

    feat = clean(feat)
    feat = add_derived_columns(feat)

    cols = (
        ["compound_name", "SMILES", "bbb_label", "logBB", "has_measured_logBB"]
        + DESCRIPTOR_NAMES
        + ["passive_permeability", "cns_difficulty"]
    )
    feat = feat[cols]
    feat.to_csv(OUTPUT_FILE, index=False)

    # ----------------------------------------------------------------- #
    # Summary printed for the report / presentation
    # ----------------------------------------------------------------- #
    print("\n--- dataset summary -------------------------------------------")
    print(f"   compounds            : {len(feat)}")
    print(f"   BBB+ (permeable)     : {int(feat.bbb_label.sum())} "
          f"({100 * feat.bbb_label.mean():.1f}%)")
    print(f"   BBB- (non-permeable) : {int((1 - feat.bbb_label).sum())}")
    print(f"   with measured logBB  : {int(feat.has_measured_logBB.sum())}")
    print(f"   descriptors          : {len(DESCRIPTOR_NAMES)}")
    print("\n   descriptor ranges:")
    print(feat[DESCRIPTOR_NAMES].describe().loc[["mean", "min", "max"]].T.round(2))
    print(f"\n-> written to {OUTPUT_FILE}")
    return feat


if __name__ == "__main__":
    main()
