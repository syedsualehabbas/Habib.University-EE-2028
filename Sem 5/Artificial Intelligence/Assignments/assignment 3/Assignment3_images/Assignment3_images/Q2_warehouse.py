"""
CS 351 - Assignment 03, Part B Q2
Warehouse robot planning with Value Iteration (and Policy Iteration for the bonus).

Map characters:
    . = free, # = shelf, G = packing station (+100),
    X = spill zone (-100), S = start

Reward rule used everywhere (same as the hand-written Part A2):
  * a move that ends in G gives +100 and the episode ends,
  * a move that ends in X gives -100 and the episode ends,
  * every other move (including bumping into a shelf/wall) gives the living reward r.
"""

import argparse
import os
import time
from collections import deque

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import TwoSlopeNorm
from matplotlib.patches import Rectangle


ACTIONS = ["U", "D", "L", "R"]
MOVES = {"U": (-1, 0), "D": (1, 0), "L": (0, -1), "R": (0, 1)}
PERP = {"U": ("L", "R"), "D": ("L", "R"), "L": ("U", "D"), "R": ("U", "D")}
ARROW = {"U": (0, -0.35), "D": (0, 0.35), "L": (-0.35, 0), "R": (0.35, 0)}


# ----------------------------------------------------------------------
# Map loading
# ----------------------------------------------------------------------

def load_grid(path):
    """Load the warehouse map as a 2-D array of single characters."""
    with open(path) as f:
        lines = [ln.rstrip("\r\n").strip() for ln in f if ln.strip() != ""]
    if not lines:
        raise ValueError("empty map file")
    if len({len(ln) for ln in lines}) != 1:
        raise ValueError("all map rows must have the same length")
    bad = set("".join(lines)) - set(".#GXS")
    if bad:
        raise ValueError(f"unknown map symbols: {sorted(bad)}")
    grid = np.array([list(ln) for ln in lines])
    if not (grid == "S").any():
        raise ValueError("map has no start cell S")
    return grid


# ----------------------------------------------------------------------
# Warehouse environment
# ----------------------------------------------------------------------

class Warehouse:
    def __init__(self, grid, goal_reward=100.0, spill_reward=-100.0,
                 p_intended=0.8):
        self.grid = grid
        self.H, self.W = grid.shape
        self.p = p_intended
        self.goal_reward = goal_reward
        self.spill_reward = spill_reward

        # states = every cell that is not a shelf
        self.idx = -np.ones((self.H, self.W), dtype=int)
        self.cells = []
        for r in range(self.H):
            for c in range(self.W):
                if grid[r, c] != "#":
                    self.idx[r, c] = len(self.cells)
                    self.cells.append((r, c))
        self.nS = len(self.cells)
        ch = np.array([grid[r, c] for r, c in self.cells])
        self.is_goal = ch == "G"
        self.is_spill = ch == "X"
        self.is_terminal = self.is_goal | self.is_spill
        self.start = int(np.where(ch == "S")[0][0])
        self._trans = {}                      # cache: stochastic flag -> (probs, nxt)

    def _move(self, c, action):
        """Next cell when taking `action` from cell c=(row, col); bumping leaves it in place."""
        dr, dc = MOVES[action]
        r, k = c[0] + dr, c[1] + dc
        if 0 <= r < self.H and 0 <= k < self.W and self.grid[r, k] != "#":
            return (r, k)
        return c

    def _transitions(self, stochastic):
        """
        Returns (probs, nxt).
        probs[k]      probability of outcome k  (0 = intended move, 1 and 2 = the two slips)
        nxt[a, k, s]  index of the next state when taking action a in state s and outcome k happens
        """
        if stochastic in self._trans:
            return self._trans[stochastic]
        if stochastic:
            probs = np.array([self.p, (1 - self.p) / 2, (1 - self.p) / 2])
        else:
            probs = np.array([1.0, 0.0, 0.0])
        nxt = np.zeros((4, 3, self.nS), dtype=int)
        for s, cell in enumerate(self.cells):
            for a_i, a in enumerate(ACTIONS):
                outcomes = [a, PERP[a][0], PERP[a][1]]
                for k, act in enumerate(outcomes):
                    nxt[a_i, k, s] = self.idx[self._move(cell, act)]
        self._trans[stochastic] = (probs, nxt)
        return probs, nxt

    def _rewards(self, r):
        """Reward received when a move ENDS in each state."""
        return np.where(self.is_goal, self.goal_reward,
                        np.where(self.is_spill, self.spill_reward, r))

    def q_values(self, V, stochastic, gamma, r):
        """Q[s, a] = sum_s' P(s'|s,a) * (reward(s') + gamma * V(s')).  Returns (nS, 4)."""
        probs, nxt = self._transitions(stochastic)
        target = self._rewards(r) + gamma * np.where(self.is_terminal, 0.0, V)
        Q = np.zeros((self.nS, 4))
        for a in range(4):
            for k in range(3):
                if probs[k] > 0:
                    Q[:, a] += probs[k] * target[nxt[a, k]]
        return Q

    def value_iteration(self, stochastic=False, gamma=0.9, r=-1.0,
                        theta=1e-4, max_iter=100000):
        """Repeat the Bellman optimality update until the biggest change is below theta.
        Returns (V, number_of_iterations). Terminal states keep value 0 (their reward is
        collected on the move that enters them)."""
        V = np.zeros(self.nS)
        for it in range(1, max_iter + 1):
            Vn = self.q_values(V, stochastic, gamma, r).max(axis=1)
            Vn[self.is_terminal] = 0.0
            delta = np.abs(Vn - V).max()
            V = Vn
            if delta < theta:
                break
        return V, it

    def greedy(self, V, stochastic, gamma, r):
        """Greedy policy: array with the best action index per state (-1 for terminal states)."""
        Q = self.q_values(V, stochastic, gamma, r)
        best = Q.max(axis=1, keepdims=True)
        pol = (Q >= best - 1e-9).argmax(axis=1)          # first action among (near-)ties
        pol[self.is_terminal] = -1
        return pol

    def policy_evaluation(self, policy, stochastic, gamma, r):
        """Exact V of a fixed policy: solve (I - gamma * P_pi) V = R_pi."""
        probs, nxt = self._transitions(stochastic)
        rew = self._rewards(r)
        A = np.eye(self.nS)
        b = np.zeros(self.nS)
        for s in range(self.nS):
            if self.is_terminal[s]:
                continue
            a = policy[s]
            for k in range(3):
                if probs[k] > 0:
                    s2 = nxt[a, k, s]
                    b[s] += probs[k] * rew[s2]
                    if not self.is_terminal[s2]:
                        A[s, s2] -= gamma * probs[k]
        return np.linalg.solve(A, b)

    def policy_iteration(self, stochastic=True, gamma=0.9, r=-1.0,
                         max_iter=1000):
        """Evaluate the policy, improve it greedily, repeat until it stops changing.
        Returns (policy, V, number_of_iterations)."""
        pol = np.zeros(self.nS, dtype=int)               # start: always Up
        pol[self.is_terminal] = -1
        for it in range(1, max_iter + 1):
            V = self.policy_evaluation(pol, stochastic, gamma, r)
            Q = self.q_values(V, stochastic, gamma, r)
            best = Q.max(axis=1)
            new = (Q >= best[:, None] - 1e-9).argmax(axis=1)
            keep = Q[np.arange(self.nS), np.maximum(pol, 0)] >= best - 1e-9
            new = np.where(keep, pol, new)               # keep old action when still optimal
            new[self.is_terminal] = -1
            if np.array_equal(new, pol):
                break
            pol = new
        return pol, V, it

    def simulate(self, policy, episodes=1000, r=-1.0,
                 max_steps=500, seed=0):
        """Run the policy in the STOCHASTIC world from S (all episodes in parallel).
        Returns avg_return (undiscounted), avg_steps, success_rate (reached G),
        spill_rate (fell in X) and timeout_rate (still moving after max_steps)."""
        rng = np.random.default_rng(seed)
        probs, nxt = self._transitions(True)
        rew = self._rewards(r)
        s = np.full(episodes, self.start)
        alive = np.ones(episodes, dtype=bool)
        ret = np.zeros(episodes)
        steps = np.zeros(episodes)
        for _ in range(max_steps):
            if not alive.any():
                break
            u = rng.random(episodes)
            k = np.where(u < probs[0], 0, np.where(u < probs[0] + probs[1], 1, 2))
            a = np.maximum(policy[s], 0)
            s2 = nxt[a, k, s]
            ret += np.where(alive, rew[s2], 0.0)
            steps += alive
            s = np.where(alive, s2, s)
            alive &= ~self.is_terminal[s]
        return dict(avg_return=float(ret.mean()), avg_steps=float(steps.mean()),
                    success_rate=float(self.is_goal[s].mean()),
                    spill_rate=float(self.is_spill[s].mean()),
                    timeout_rate=float(alive.mean()))

    def plot(self, V, policy, title, ax, mark=None):
        """Heatmap of V with the policy arrows on top. `mark` = list of (row, col) to outline."""
        disp = np.full((self.H, self.W), np.nan)
        for s, (r, c) in enumerate(self.cells):
            disp[r, c] = (self.goal_reward if self.is_goal[s]
                          else self.spill_reward if self.is_spill[s] else V[s])
        vmin, vmax = min(np.nanmin(disp), -1.0), max(np.nanmax(disp), 1.0)
        cmap = plt.get_cmap("RdYlGn").copy()
        cmap.set_bad("0.3")                                # shelves
        im = ax.imshow(disp, cmap=cmap, norm=TwoSlopeNorm(vmin=vmin, vcenter=0, vmax=vmax))
        ax.figure.colorbar(im, ax=ax, fraction=0.046, pad=0.02)
        show_num = max(self.H, self.W) <= 12
        for s, (r, c) in enumerate(self.cells):
            if self.is_terminal[s]:
                ax.text(c, r, "G" if self.is_goal[s] else "X", ha="center", va="center",
                        fontsize=11, fontweight="bold")
                continue
            if s == self.start:
                ax.text(c - 0.38, r - 0.3, "S", fontsize=8, fontweight="bold", color="navy")
            dy_off = -0.1 if show_num else 0.0
            dx, dy = ARROW[ACTIONS[policy[s]]]
            ax.arrow(c - dx / 2, r - dy / 2 + dy_off, dx, dy, head_width=0.17,
                     length_includes_head=True, color="k")
            if show_num:
                ax.text(c, r + 0.36, f"{V[s]:.1f}", ha="center", va="center", fontsize=6)
        for (r, c) in (mark or []):
            ax.add_patch(Rectangle((c - 0.5, r - 0.5), 1, 1, fill=False, ec="blue", lw=2.5))
        ax.set_title(title, fontsize=9)
        ax.set_xticks([]); ax.set_yticks([])


# ----------------------------------------------------------------------
# Random warehouse map
# ----------------------------------------------------------------------

def random_map(n=20, shelf=0.22, spills=12, seed=3):
    """Random n x n map (S bottom-left, G top-right) where G can be reached from S
    without stepping on a shelf or spill zone."""
    rng = np.random.default_rng(seed)
    for _ in range(10000):
        g = np.full((n, n), ".")
        g[rng.random((n, n)) < shelf] = "#"
        g[n - 1, 0], g[0, n - 1] = "S", "G"
        free = [(r, c) for r in range(n) for c in range(n) if g[r, c] == "."]
        for i in rng.choice(len(free), size=min(spills, len(free)), replace=False):
            g[free[i]] = "X"
        seen, q = {(n - 1, 0)}, deque([(n - 1, 0)])
        while q:
            r, c = q.popleft()
            for dr, dc in MOVES.values():
                r2, c2 = r + dr, c + dc
                if (0 <= r2 < n and 0 <= c2 < n and (r2, c2) not in seen
                        and g[r2, c2] not in "#X"):
                    seen.add((r2, c2)); q.append((r2, c2))
        if (0, n - 1) in seen:
            return g
    raise RuntimeError("could not build a reachable map")


# ----------------------------------------------------------------------
# Main experiments
# ----------------------------------------------------------------------

def table_png(header, rows, path, title=None, col_w=1.7):
    """Save a table as an image (for pasting into report.pdf)."""
    fig, ax = plt.subplots(figsize=(max(4, col_w * len(header)), 0.45 * (len(rows) + 2)))
    ax.axis("off")
    t = ax.table(cellText=[[str(c) for c in r] for r in rows], colLabels=header,
                 loc="center", cellLoc="center")
    t.auto_set_font_size(False)
    t.set_fontsize(9)
    t.scale(1, 1.4)
    if title:
        ax.set_title(title, fontsize=10)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--map", default="maps/warehouse.txt")
    parser.add_argument("--out", default="out/q2")
    args = parser.parse_args()

    os.makedirs(args.out, exist_ok=True)
    grid = load_grid(args.map)
    env = Warehouse(grid)
    print(f"Map {args.map}: {grid.shape[0]}x{grid.shape[1]}, {env.nS} states")
    S_cell = env.cells[env.start]

    # ---------------- Part (a): deterministic Value Iteration ----------------
    Vd, it_d = env.value_iteration(stochastic=False, gamma=0.9, r=-1.0)
    pol_d = env.greedy(Vd, False, 0.9, -1.0)
    fig, ax = plt.subplots(figsize=(7, 6))
    env.plot(Vd, pol_d, f"Deterministic world: V* and policy (gamma=0.9, r=-1)\n{it_d} iterations", ax)
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "q2a_deterministic.png"), dpi=140); plt.close(fig)
    print(f"\n[Q2.1] deterministic VI converged in {it_d} iterations; V*(S) = {Vd[env.start]:.2f}")

    # ---------------- Part (b): stochastic Value Iteration ----------------
    Vs, it_s = env.value_iteration(stochastic=True, gamma=0.9, r=-1.0)
    pol_s = env.greedy(Vs, True, 0.9, -1.0)
    diff = [s for s in range(env.nS) if not env.is_terminal[s] and pol_d[s] != pol_s[s]]
    marks = [env.cells[s] for s in diff]
    fig, ax = plt.subplots(figsize=(7, 6))
    env.plot(Vs, pol_s, f"Stochastic world: V* and policy (gamma=0.9, r=-1)\n{it_s} iterations, "
             "blue boxes = differs from deterministic policy", ax, mark=marks)
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "q2b_stochastic.png"), dpi=140); plt.close(fig)
    fig, axs = plt.subplots(1, 2, figsize=(13, 5.5))
    env.plot(Vd, pol_d, "Deterministic policy", axs[0], mark=marks)
    env.plot(Vs, pol_s, "Stochastic policy", axs[1], mark=marks)
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "q2b_compare.png"), dpi=130); plt.close(fig)
    print(f"\n[Q2.2] stochastic VI converged in {it_s} iterations; V*(S) = {Vs[env.start]:.2f}")
    print(f"       {len(diff)} cells where the policies differ:")
    Qs = env.q_values(Vs, True, 0.9, -1.0)
    for s in diff:
        r, c = env.cells[s]
        print(f"       cell ({r},{c}): deterministic -> {ACTIONS[pol_d[s]]}, stochastic -> {ACTIONS[pol_s[s]]}"
              f"   Q(stoch world) U/D/L/R = {np.round(Qs[s], 1).tolist()}")

    # ---------------- Part (c): policy simulation ----------------
    rows = []
    for name, pol in (("deterministic-world policy", pol_d), ("stochastic-world policy", pol_s)):
        res = env.simulate(pol, episodes=1000, r=-1.0)
        exact = env.policy_evaluation(pol, True, 0.9, -1.0)[env.start]
        rows.append([name, f"{res['avg_return']:.1f}", f"{res['avg_steps']:.1f}",
                     f"{100 * res['success_rate']:.1f}%", f"{100 * res['spill_rate']:.1f}%",
                     f"{exact:.1f}"])
    hdr = ["policy (run in stochastic world)", "avg return", "avg steps", "success rate",
           "fell in spill", "exact discounted V(S)"]
    table_png(hdr, rows, os.path.join(args.out, "q2c_simulation_table.png"),
              "1000 episodes in the stochastic world", col_w=2.2)
    print("\n[Q2.3] " + " | ".join(hdr))
    for r_ in rows:
        print("       " + " | ".join(r_))

    # ---------------- Part (d): parameter sweep ----------------
    gammas, rewards = (0.5, 0.9, 0.99), (-5, -1, 0, 1)
    rows, store = [], {}
    for g in gammas:
        for r in rewards:
            V, it = env.value_iteration(stochastic=True, gamma=g, r=float(r))
            pol = env.greedy(V, True, g, float(r))
            res = env.simulate(pol, episodes=1000, r=float(r))
            store[(g, r)] = (V, pol, res)
            rows.append([g, r, it, f"{100 * res['success_rate']:.1f}%", f"{res['avg_steps']:.1f}",
                         f"{100 * res['spill_rate']:.1f}%", f"{100 * res['timeout_rate']:.1f}%"])
    hdr = ["gamma", "r", "VI iterations", "success rate", "avg steps", "fell in spill", "never finished"]
    table_png(hdr, rows, os.path.join(args.out, "q2d_sweep_table.png"), "Stochastic world: gamma x r sweep")
    print("\n[Q2.4] " + " | ".join(hdr))
    for r_ in rows:
        print("       " + " | ".join(map(str, r_)))
    chosen = [(0.9, -1), (0.99, -1), (0.5, -1), (0.9, -5), (0.9, 0), (0.99, 1)]
    fig, axs = plt.subplots(2, 3, figsize=(17, 10))
    for ax, key in zip(axs.ravel(), chosen):
        V, pol, res = store[key]
        env.plot(V, pol, f"gamma={key[0]}, r={key[1]}   success {100 * res['success_rate']:.0f}%, "
                 f"steps {res['avg_steps']:.0f}", ax)
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "q2d_policies.png"), dpi=110); plt.close(fig)

    # ---------------- Bonus: Policy Iteration vs Value Iteration (20x20) ----------------
    big = Warehouse(random_map(20))
    fig, ax = plt.subplots(figsize=(6, 5))
    big.plot(np.zeros(big.nS), np.zeros(big.nS, dtype=int), "random 20x20 map", ax)
    plt.close(fig)
    reps = 5
    t0 = time.perf_counter()
    for _ in range(reps):
        Vv, it_v = big.value_iteration(stochastic=True, gamma=0.9, r=-1.0)
    t_v = (time.perf_counter() - t0) / reps
    t0 = time.perf_counter()
    for _ in range(reps):
        pol_p, Vp, it_p = big.policy_iteration(stochastic=True, gamma=0.9, r=-1.0)
    t_p = (time.perf_counter() - t0) / reps
    pol_v = big.greedy(Vv, True, 0.9, -1.0)
    same_val = float(np.abs(big.policy_evaluation(pol_v, True, 0.9, -1.0) - Vp).max())
    rows = [["Value Iteration", it_v, f"{1000 * t_v:.1f}"], ["Policy Iteration", it_p, f"{1000 * t_p:.1f}"]]
    table_png(["method", "iterations", "time (ms)"], rows, os.path.join(args.out, "q2_bonus_table.png"),
              "20x20 map, stochastic, gamma=0.9, r=-1")
    fig, axs = plt.subplots(1, 2, figsize=(14, 6))
    big.plot(Vv, pol_v, f"Value Iteration ({it_v} iterations)", axs[0])
    big.plot(Vp, pol_p, f"Policy Iteration ({it_p} iterations)", axs[1])
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "q2_bonus_maps.png"), dpi=110); plt.close(fig)
    print(f"\n[Bonus] 20x20: VI {it_v} iterations, {1000 * t_v:.1f} ms | PI {it_p} iterations, "
          f"{1000 * t_p:.1f} ms | max value difference between the two answers: {same_val:.2e}")
    print("\nDone. Figures saved in", args.out)


if __name__ == "__main__":
    main()