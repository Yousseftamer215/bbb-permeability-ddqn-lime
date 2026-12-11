"""
================================================================================
 STEP 3 - AGENTS:  DDQN (proposed)  +  BASELINES
================================================================================
 Project : Blood-Brain Barrier (BBB) Permeability Enhancement for CNS Drug
           Design Using DDQN and LIME

 Contents
 --------
   QNetwork          - shared MLP used by both deep agents
   ReplayBuffer      - uniform experience replay
   DQNAgent          - standard DQN (max over the TARGET network)
   DDQNAgent         - Double DQN (ONLINE net selects, TARGET net evaluates)
   TabularQAgent     - tabular Q-learning on a discretised state (baseline)
   RuleBasedAgent    - fixed clinical-style protocol (baseline)
   RandomAgent       - uniform random policy (lower bound)

 The only difference between DQNAgent and DDQNAgent is the target computation,
 which is exactly the decoupling that removes DQN's maximisation bias:

     DQN   :  y = r + gamma * max_a' Q_target(s', a')
     DDQN  :  y = r + gamma * Q_target( s', argmax_a' Q_online(s', a') )

 Keeping everything else identical makes the comparison a clean ablation.
================================================================================
"""

from __future__ import annotations

import random
from collections import deque

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F


# --------------------------------------------------------------------------- #
# Q-network
# --------------------------------------------------------------------------- #
class QNetwork(nn.Module):
    """Three-layer MLP mapping a 12-dim state to Q-values for every action."""

    def __init__(self, state_dim: int, n_actions: int, hidden: int = 128):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(state_dim, hidden), nn.ReLU(),
            nn.Linear(hidden, hidden), nn.ReLU(),
            nn.Linear(hidden, n_actions),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


# --------------------------------------------------------------------------- #
# Replay buffer
# --------------------------------------------------------------------------- #
class ReplayBuffer:
    """Uniform experience replay over (s, a, r, s', done) tuples."""

    def __init__(self, capacity: int = 100_000):
        self.buffer: deque = deque(maxlen=capacity)

    def push(self, s, a, r, s2, done) -> None:
        self.buffer.append((s, a, r, s2, float(done)))

    def sample(self, batch_size: int):
        batch = random.sample(self.buffer, batch_size)
        s, a, r, s2, d = map(np.array, zip(*batch))
        return (torch.as_tensor(s, dtype=torch.float32),
                torch.as_tensor(a, dtype=torch.int64),
                torch.as_tensor(r, dtype=torch.float32),
                torch.as_tensor(s2, dtype=torch.float32),
                torch.as_tensor(d, dtype=torch.float32))

    def __len__(self) -> int:
        return len(self.buffer)


# --------------------------------------------------------------------------- #
# Deep agents
# --------------------------------------------------------------------------- #
class DQNAgent:
    """
    Standard Deep Q-Network.  Also serves as the parent class of DDQNAgent:
    the two differ ONLY in `_target_q`.
    """

    name = "DQN"
    double = False

    def __init__(self, state_dim: int, n_actions: int, seed: int = 0,
                 lr: float = 5e-4, gamma: float = 0.99,
                 batch_size: int = 64, buffer_size: int = 100_000,
                 target_update: int = 250, hidden: int = 128,
                 eps_start: float = 1.0, eps_end: float = 0.05,
                 eps_decay_steps: int = 25_000):
        torch.manual_seed(seed)
        np.random.seed(seed)
        random.seed(seed)

        self.n_actions = n_actions
        self.gamma = gamma
        self.batch_size = batch_size
        self.target_update = target_update

        self.online = QNetwork(state_dim, n_actions, hidden)
        self.target = QNetwork(state_dim, n_actions, hidden)
        self.target.load_state_dict(self.online.state_dict())
        self.target.eval()

        self.optimizer = torch.optim.Adam(self.online.parameters(), lr=lr)
        self.memory = ReplayBuffer(buffer_size)

        self.eps_start, self.eps_end = eps_start, eps_end
        self.eps_decay_steps = eps_decay_steps
        self.steps = 0
        self.rng = np.random.default_rng(seed)

        # diagnostics collected for the convergence / stability analysis
        self.loss_history: list[float] = []
        self.q_history: list[float] = []

    # -- policy ----------------------------------------------------------- #
    @property
    def epsilon(self) -> float:
        frac = min(1.0, self.steps / self.eps_decay_steps)
        return self.eps_start + frac * (self.eps_end - self.eps_start)

    def act(self, state: np.ndarray, greedy: bool = False) -> int:
        if not greedy and self.rng.random() < self.epsilon:
            return int(self.rng.integers(self.n_actions))
        with torch.no_grad():
            q = self.online(torch.as_tensor(state, dtype=torch.float32).unsqueeze(0))
        return int(q.argmax(dim=1).item())

    def q_values(self, states: np.ndarray) -> np.ndarray:
        """Batch Q-values - used by LIME and by the policy-analysis figures."""
        with torch.no_grad():
            return self.online(
                torch.as_tensor(np.atleast_2d(states), dtype=torch.float32)
            ).numpy()

    # -- learning --------------------------------------------------------- #
    def _target_q(self, next_states: torch.Tensor) -> torch.Tensor:
        """DQN target: the TARGET network both selects and evaluates."""
        with torch.no_grad():
            return self.target(next_states).max(dim=1).values

    def learn(self) -> float | None:
        if len(self.memory) < max(self.batch_size, 1000):
            return None

        s, a, r, s2, d = self.memory.sample(self.batch_size)
        q_sa = self.online(s).gather(1, a.unsqueeze(1)).squeeze(1)
        target = r + self.gamma * (1.0 - d) * self._target_q(s2)

        loss = F.smooth_l1_loss(q_sa, target)
        self.optimizer.zero_grad()
        loss.backward()
        nn.utils.clip_grad_norm_(self.online.parameters(), 10.0)
        self.optimizer.step()

        if self.steps % self.target_update == 0:
            self.target.load_state_dict(self.online.state_dict())

        self.loss_history.append(float(loss.item()))
        self.q_history.append(float(q_sa.mean().item()))
        return float(loss.item())

    def observe(self, s, a, r, s2, done) -> None:
        self.memory.push(s, a, r, s2, done)
        self.steps += 1


class DDQNAgent(DQNAgent):
    """
    Double DQN - the proposed model.

    The online network chooses the greedy next action and the target network
    supplies its value.  Because the two estimates are produced by different
    parameter sets, the positive bias of the max operator in standard DQN is
    largely removed, which matters here: an over-optimistic Q-value for an
    aggressive sonication setting translates directly into excess simulated
    tissue damage.
    """

    name = "DDQN"
    double = True

    def _target_q(self, next_states: torch.Tensor) -> torch.Tensor:
        with torch.no_grad():
            best_actions = self.online(next_states).argmax(dim=1, keepdim=True)
            return self.target(next_states).gather(1, best_actions).squeeze(1)


# --------------------------------------------------------------------------- #
# Classical baselines
# --------------------------------------------------------------------------- #
class TabularQAgent:
    """
    Tabular Q-learning on a coarsely discretised state.

    Only the three most decision-relevant state components are discretised
    (passive permeability, opening level, damage); the full 12-dim continuous
    state is far too large to tabulate.  This baseline exists precisely to show
    WHY function approximation is needed for this problem.
    """

    name = "Tabular-Q"

    def __init__(self, n_actions: int, seed: int = 0,
                 bins: int = 6, lr: float = 0.15, gamma: float = 0.99,
                 eps_start: float = 1.0, eps_end: float = 0.05,
                 eps_decay_steps: int = 25_000):
        self.n_actions = n_actions
        self.bins = bins
        self.lr, self.gamma = lr, gamma
        self.eps_start, self.eps_end = eps_start, eps_end
        self.eps_decay_steps = eps_decay_steps
        self.steps = 0
        self.rng = np.random.default_rng(seed)
        self.Q = np.zeros((bins, bins, bins, n_actions), dtype=np.float64)

    def _key(self, state: np.ndarray) -> tuple[int, int, int]:
        passive, opening, damage = state[6], state[7], state[8]
        b = self.bins - 1
        return (int(np.clip(passive * b, 0, b)),
                int(np.clip(opening * b, 0, b)),
                int(np.clip(damage * b, 0, b)))

    @property
    def epsilon(self) -> float:
        frac = min(1.0, self.steps / self.eps_decay_steps)
        return self.eps_start + frac * (self.eps_end - self.eps_start)

    def act(self, state: np.ndarray, greedy: bool = False) -> int:
        if not greedy and self.rng.random() < self.epsilon:
            return int(self.rng.integers(self.n_actions))
        return int(np.argmax(self.Q[self._key(state)]))

    def observe(self, s, a, r, s2, done) -> None:
        k, k2 = self._key(s), self._key(s2)
        target = r + (0.0 if done else self.gamma * self.Q[k2].max())
        self.Q[k][a] += self.lr * (target - self.Q[k][a])
        self.steps += 1

    def learn(self):            # learning happens inside observe()
        return None


class RuleBasedAgent:
    """
    Traditional rule-based controller - a fixed clinical-style protocol.

    Mirrors how focused-ultrasound BBB opening is actually delivered today:
    sonicate at a preset low pressure until a target opening level is reached,
    then stop sonicating and let the barrier reseal; resume if it drops too far.
    It uses the SAME information the RL agent has, but applies one hand-written
    rule to every drug candidate - it cannot personalise the target opening.

    IMPORTANT - this baseline is TUNED, not guessed.
    ------------------------------------------------
    A baseline whose hyper-parameters were picked by hand is not a fair
    comparison, and "did you tune your baseline?" is the first question such a
    result invites.  So `tune_rule_based()` in train.py sweeps both parameters
    (10 target levels x 9 sonication settings = 90 configurations) and selects
    the best one.

    The sweep runs on the TRAINING molecules only.  Tuning on the held-out set
    would leak test information into the baseline and invalidate the
    comparison, so the chosen configuration never sees the test pool before
    evaluation.  The defaults below are what that sweep selects; they are
    recomputed at every run rather than trusted as constants.
    """

    name = "Rule-based"

    def __init__(self, n_actions: int, target_opening: float = 0.30,
                 sonication_action: int = 2, **_):
        self.n_actions = n_actions
        self.target = target_opening
        self.sonication_action = sonication_action   # P-low / D-med
        self.steps = 0
        self.epsilon = 0.0

    def act(self, state: np.ndarray, greedy: bool = True) -> int:
        opening = state[7]
        return 0 if opening >= self.target else self.sonication_action

    def observe(self, *args, **kwargs) -> None:
        self.steps += 1

    def learn(self):
        return None


class RandomAgent:
    """Uniform random action selection - the lower bound on performance."""

    name = "Random"

    def __init__(self, n_actions: int, seed: int = 0, **_):
        self.n_actions = n_actions
        self.rng = np.random.default_rng(seed)
        self.steps = 0
        self.epsilon = 0.0

    def act(self, state: np.ndarray, greedy: bool = False) -> int:
        return int(self.rng.integers(self.n_actions))

    def observe(self, *args, **kwargs) -> None:
        self.steps += 1

    def learn(self):
        return None
