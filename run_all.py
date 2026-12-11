"""
================================================================================
 RUN THE COMPLETE PROJECT PIPELINE
================================================================================
 Blood-Brain Barrier (BBB) Permeability Enhancement for CNS Drug Design
 Using DDQN and LIME

 Usage:   python run_all.py

 Executes, in order:
   1. src/data_prep.py      B3DB -> cleaned descriptor table
   2. src/train.py          DDQN + DQN + Tabular-Q + baselines (3 seeds)
   3. src/lime_explain.py   LIME explanations of the trained DDQN policy
   4. src/figures.py        all report / presentation figures

 Total runtime on a laptop CPU: roughly 25-40 minutes (training dominates).
================================================================================
"""

import os
import subprocess
import sys
import time

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")

STEPS = [
    ("1/4  Dataset preparation", "data_prep.py"),
    ("2/4  Training DDQN + baselines", "train.py"),
    ("3/4  LIME explanations", "lime_explain.py"),
    ("4/4  Figures", "figures.py"),
]


def main() -> None:
    for title, script in STEPS:
        print("\n" + "#" * 70)
        print(f"#  {title}")
        print("#" * 70, flush=True)
        t0 = time.time()
        result = subprocess.run([sys.executable, script], cwd=SRC)
        if result.returncode != 0:
            print(f"\n!! {script} failed with exit code {result.returncode}")
            sys.exit(result.returncode)
        print(f"   ({time.time() - t0:.1f}s)")
    print("\nPipeline complete. See results/ and results/figures/.")


if __name__ == "__main__":
    main()
