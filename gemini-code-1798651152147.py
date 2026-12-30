#!/usr/bin/env python3
"""
tents_server.py — Complete Python 3 Backend & Chrome UI for Tents & Trees (DAA Lab)
Zero external dependencies (Python 3 standard library only).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

DEFAULT_NODE_CAP = 200_000
MAX_BODY_BYTES = 1_048_576

# Cell states: 0 = empty, 1 = tent, 2 = crossed out (X), -1 = tree
Cell = Tuple[int, int]

# Preset puzzles (0-indexed internally; converted from 1-indexed)
PRESETS: Dict[str, Dict[str, Any]] = {
    "default_8x8": {
        "name": "Your 8×8 Puzzle (tents_game.py)",
        "rows": 8,
        "cols": 8,
        "row_clues": [2, 1, 0, 4, 0, 2, 1, 2],
        "col_clues": [2, 2, 1, 2, 1, 2, 1, 1],
        # Converted from 1-indexed [(1,3),(1,8),(2,1),(3,3),(3,5),(5,1),(5,2),(5,7),(7,2),(7,6),(8,4),(8,5)]
        "trees": [
            [0, 2], [0, 7], [1, 0], [2, 2], [2, 4], [4, 0],
            [4, 1], [4, 6], [6, 1], [6, 5], [7, 3], [7, 4],
        ],
    },
    "easy_6x6": {
        "name": "6×6 Easy (7 Trees)",
        "rows": 6,
        "cols": 6,
        "row_clues": [2, 0, 2, 1, 1, 1],
        "col_clues": [2, 1, 1, 1, 1, 1],
        "trees": [[0, 1], [0, 4], [2, 0], [2, 3], [3, 5], [4, 2], [5, 4]],
    },
}


class TentsEngine:
    @staticmethod
    def beside(a: Cell, b: Cell) -> bool:
        """Orthogonally adjacent (up, down, left, right)."""
        return abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1

    @staticmethod
    def touching(a: Cell, b: Cell) -> bool:
        """8-directionally adjacent (including diagonals)."""
        return max(abs(a[0] - b[0]), abs(a[1] - b[1])) == 1

    @staticmethod
    def orthogonal_neighbors(r: int, c: int, rows: int, cols: int) -> List[Cell]:
        out: List[Cell] = []
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols:
                out.append((nr, nc))
        return out

    @staticmethod
    def make_empty_board(rows: int, cols: int, trees: List[List[int]]) -> List[List[int]]:
        board = [[0] * cols for _ in range(rows)]
        for r, c in trees:
            board[r][c] = -1
        return board

    @staticmethod
    def bipartite_matching(
        trees: List[Cell], tents: Set[Cell], rows: int, cols: int
    ) -> Dict[Cell, Cell]:
        """Maximum bipartite matching {tent: tree} using augmenting paths."""
        match: Dict[Cell, Cell] = {}

        def assign(tree: Cell, seen: Set[Cell]) -> bool:
            for nb in TentsEngine.orthogonal_neighbors(tree[0], tree[1], rows, cols):
                if nb in tents and nb not in seen:
                    seen.add(nb)
                    if nb not in match or assign(match[nb], seen):
                        match[nb] = tree
                        return True
            return False

        for t in trees:
            assign(t, set())
        return match

    @staticmethod
    def evaluate_board(
        board: List[List[int]],
        trees: List[List[int]],
        row_clues: List[int],
        col_clues: List[int],
    ) -> Dict[str, Any]:
        rows = len(board)
        cols = len(board[0]) if rows else 0
        tree_cells: List[Cell] = [(r, c) for r, c in trees]
        tents: Set[Cell] = {
            (r, c) for r in range(rows) for c in range(cols) if board[r][c] == 1
        }

        row_counts = [sum(1 for c in range(cols) if board[r][c] == 1) for r in range(rows)]
        col_counts = [sum(1 for r in range(rows) if board[r][c] == 1) for c in range(cols)]

        conflicts: Set[Cell] = set()
        tent_list = list(tents)
        for i in range(len(tent_list)):
            for j in range(i + 1, len(tent_list)):
                if TentsEngine.touching(tent_list[i], tent_list[j]):
                    conflicts.add(tent_list[i])
                    conflicts.add(tent_list[j])

        match = TentsEngine.bipartite_matching(tree_cells, tents, rows, cols)
        row_over = [row_counts[r] > row_clues[r] for r in range(rows)]
        col_over = [col_counts[c] > col_clues[c] for c in range(cols)]
        rule_broken = bool(conflicts) or any(row_over) or any(col_over)

        solved = (
            not rule_broken
            and len(tents) == len(tree_cells)
            and len(match) == len(tree_cells)
            and row_counts == row_clues
            and col_counts == col_clues
        )

        return {
            "board": board,
            "rows": rows,
            "cols": cols,
            "trees": trees,
            "row_clues": row_clues,
            "col_clues": col_clues,
            "row_counts": row_counts,
            "col_counts": col_counts,
            "conflicts": [[r, c] for r, c in sorted(conflicts)],
            "matched_count": len(match),
            "total_trees": len(tree_cells),
            "rule_broken": rule_broken,
            "solved": solved,
        }


class Solvers:
    @staticmethod
    def _candidate_map(
        rows: int,
        cols: int,
        trees: List[Cell],
        row_clues: List[int],
        col_clues: List[int],
    ) -> List[List[Cell]]:
        """Precompute legal orthogonal candidate cells for each tree."""
        tree_set = set(trees)
        cands: List[List[Cell]] = []
        for tr, tc in trees:
            opts = [
                (nr, nc)
                for nr, nc in TentsEngine.orthogonal_neighbors(tr, tc, rows, cols)
                if (nr, nc) not in tree_set and row_clues[nr] > 0 and col_clues[nc] > 0
            ]
            cands.append(opts)
        return cands

    @staticmethod
    def backtracking(
        rows: int,
        cols: int,
        trees: List[List[int]],
        row_clues: List[int],
        col_clues: List[int],
        cap: int = DEFAULT_NODE_CAP,
    ) -> Dict[str, Any]:
        """
        Standard Backtracking (DFS):
        Assigns one tent to each tree in fixed order, checking local constraints.
        """
        t0 = time.perf_counter()
        tree_cells: List[Cell] = [(r, c) for r, c in trees]
        cands = Solvers._candidate_map(rows, cols, tree_cells, row_clues, col_clues)
        n = len(tree_cells)

        row_used = [0] * rows
        col_used = [0] * cols
        placed: Set[Cell] = set()
        solution: List[Cell] = []

        nodes = 0
        capped = False
        found = False

        def can_place(r: int, c: int) -> bool:
            if (r, c) in placed:
                return False
            if row_used[r] + 1 > row_clues[r] or col_used[c] + 1 > col_clues[c]:
                return False
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if (dr or dc) and (r + dr, c + dc) in placed:
                        return False
            return True

        def dfs(idx: int) -> bool:
            nonlocal nodes, capped, found, solution
            if nodes >= cap:
                capped = True
                return False
            nodes += 1

            if idx == n:
                if row_used == row_clues and col_used == col_clues:
                    found = True
                    return True
                return False

            for r, c in cands[idx]:
                if capped:
                    return False
                if can_place(r, c):
                    placed.add((r, c))
                    row_used[r] += 1
                    col_used[c] += 1
                    solution.append((r, c))

                    if dfs(idx + 1):
                        return True

                    solution.pop()
                    row_used[r] -= 1
                    col_used[c] -= 1
                    placed.remove((r, c))
            return False

        dfs(0)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        status = "SOLVED" if found else ("CAPPED" if capped else "UNSOLVABLE")
        return {
            "id": "bt",
            "name": "Backtracking (DFS)",
            "status": status,
            "moves": [[r, c] for r, c in solution],
            "nodes": nodes,
            "pruned": 0,
            "cap": cap,
            "time_ms": elapsed_ms,
        }

    @staticmethod
    def branch_and_bound(
        rows: int,
        cols: int,
        trees: List[List[int]],
        row_clues: List[int],
        col_clues: List[int],
        cap: int = DEFAULT_NODE_CAP,
    ) -> Dict[str, Any]:
        """
        Pruned Backtracking (Branch & Bound + MRV):
        - Picks the unassigned tree with Minimum Remaining Values (MRV).
        - Prunes immediately if any unassigned tree has 0 valid placements.
        - Prunes if remaining available cells in any row/col cannot meet its clue.
        """
        t0 = time.perf_counter()
        tree_cells: List[Cell] = [(r, c) for r, c in trees]
        cands = Solvers._candidate_map(rows, cols, tree_cells, row_clues, col_clues)
        n = len(tree_cells)

        row_used = [0] * rows
        col_used = [0] * cols
        placed: Set[Cell] = set()
        assigned = [False] * n
        solution: List[Cell] = []

        nodes = 0
        pruned = 0
        capped = False
        found = False

        def can_place(r: int, c: int) -> bool:
            if (r, c) in placed:
                return False
            if row_used[r] + 1 > row_clues[r] or col_used[c] + 1 > col_clues[c]:
                return False
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if (dr or dc) and (r + dr, c + dc) in placed:
                        return False
            return True

        def dfs(done: int) -> bool:
            nonlocal nodes, pruned, capped, found
            if nodes >= cap:
                capped = True
                return False
            nodes += 1

            if done == n:
                if row_used == row_clues and col_used == col_clues:
                    found = True
                    return True
                return False

            # MRV + Forward Checking + Row/Col Capacity Bound
            best_idx = -1
            best_opts: List[Cell] = []
            row_avail = [0] * rows
            col_avail = [0] * cols
            seen_avail: Set[Cell] = set()

            for i in range(n):
                if assigned[i]:
                    continue
                valid_i = [cell for cell in cands[i] if can_place(cell[0], cell[1])]
                if not valid_i:
                    pruned += 1
                    return False
                for cell in valid_i:
                    if cell not in seen_avail:
                        seen_avail.add(cell)
                        row_avail[cell[0]] += 1
                        col_avail[cell[1]] += 1
                if best_idx == -1 or len(valid_i) < len(best_opts):
                    best_idx = i
                    best_opts = valid_i

            # Capacity bound check: can every row/col still reach its target clue?
            for r in range(rows):
                if row_used[r] + row_avail[r] < row_clues[r]:
                    pruned += 1
                    return False
            for c in range(cols):
                if col_used[c] + col_avail[c] < col_clues[c]:
                    pruned += 1
                    return False

            assigned[best_idx] = True
            for r, c in best_opts:
                if capped:
                    assigned[best_idx] = False
                    return False
                placed.add((r, c))
                row_used[r] += 1
                col_used[c] += 1
                solution.append((r, c))

                if dfs(done + 1):
                    return True

                solution.pop()
                row_used[r] -= 1
                col_used[c] -= 1
                placed.remove((r, c))

            assigned[best_idx] = False
            return False

        dfs(0)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        status = "SOLVED" if found else ("CAPPED" if capped else "UNSOLVABLE")
        return {
            "id": "bnb",
            "name": "Branch & Bound (MRV + Bounds)",
            "status": status,
            "moves": [[r, c] for r, c in solution],
            "nodes": nodes,
            "pruned": pruned,
            "cap": cap,
            "time_ms": elapsed_ms,
        }

    @staticmethod
    def build_snapshots(
        rows: int, cols: int, trees: List[List[int]], moves: List[List[int]]
    ) -> List[List[List[int]]]:
        cur = TentsEngine.make_empty_board(rows, cols, trees)
        snaps = [[row[:] for row in cur]]
        for r, c in moves:
            cur[r][c] = 1
            snaps.append([row[:] for row in cur])
        return snaps


def dispatch_action(action: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if action == "health":
        return {"ok": True, "python_version": sys.version.split()[0]}

    if action == "presets":
        return {
            "presets": [
                {"id": k, "name": v["name"], "rows": v["rows"], "cols": v["cols"]}
                for k, v in PRESETS.items()
            ]
        }

    if action == "load":
        preset_id = payload.get("preset", "default_8x8")
        if preset_id not in PRESETS:
            raise ValueError(f"Unknown preset: {preset_id}")
        p = PRESETS[preset_id]
        board = TentsEngine.make_empty_board(p["rows"], p["cols"], p["trees"])
        out = TentsEngine.evaluate_board(board, p["trees"], p["row_clues"], p["col_clues"])
        out["preset"] = preset_id
        out["name"] = p["name"]
        return out

    if action == "move":
        board = payload["board"]
        trees = payload["trees"]
        row_clues = payload["row_clues"]
        col_clues = payload["col_clues"]
        r, c = int(payload["r"]), int(payload["c"])
        if board[r][c] != -1:
            board[r][c] = (board[r][c] + 1) % 3  # 0 empty -> 1 tent -> 2 X -> 0
        return TentsEngine.evaluate_board(board, trees, row_clues, col_clues)

    if action == "hint":
        board = payload["board"]
        trees = payload["trees"]
        row_clues = payload["row_clues"]
        col_clues = payload["col_clues"]
        rows, cols = len(board), len(board[0])
        res = Solvers.branch_and_bound(rows, cols, trees, row_clues, col_clues)
        if res["status"] != "SOLVED":
            return {"found": False}
        for r, c in res["moves"]:
            if board[r][c] != 1:
                return {"found": True, "r": r, "c": c}
        return {"found": False}

    if action == "solve":
        trees = payload["trees"]
        row_clues = payload["row_clues"]
        col_clues = payload["col_clues"]
        rows, cols = len(row_clues), len(col_clues)
        algo = payload.get("algo", "bnb")
        res = (
            Solvers.backtracking(rows, cols, trees, row_clues, col_clues)
            if algo == "bt"
            else Solvers.branch_and_bound(rows, cols, trees, row_clues, col_clues)
        )
        res["snapshots"] = Solvers.build_snapshots(rows, cols, trees, res["moves"])
        return res

    if action == "compare":
        trees = payload["trees"]
        row_clues = payload["row_clues"]
        col_clues = payload["col_clues"]
        rows, cols = len(row_clues), len(col_clues)
        bt = Solvers.backtracking(rows, cols, trees, row_clues, col_clues)
        bnb = Solvers.branch_and_bound(rows, cols, trees, row_clues, col_clues)
        red = (
            round((bt["nodes"] - bnb["nodes"]) / bt["nodes"] * 100.0, 1)
            if bt["nodes"] > 0
            else 0.0
        )
        return {"bt": bt, "bnb": bnb, "reduction_pct": red}

    raise ValueError(f"Unknown action: {action}")


HTML_UI = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Tents & Trees — Python DAA Lab</title>
<style>
  :root {
    --bg: #0f172a; --panel: #1e293b; --border: #334155;
    --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8;
    --ok: #22c55e; --bad: #ef4444; --tent: #f59e0b; --tree: #16a34a;
  }
  * { box-sizing: border-box; font-family: system-ui, -apple-system, sans-serif; }
  body { margin: 0; background: var(--bg); color: var(--text); display: flex; justify-content: center; padding: 24px; }
  .app { max-width: 980px; width: 100%; display: grid; grid-template-columns: 1fr 340px; gap: 24px; }
  @media (max-width: 820px) { .app { grid-template-columns: 1fr; } }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 14px; padding: 20px; }
  h1 { margin: 0 0 6px; font-size: 1.4rem; }
  .sub { color: var(--muted); font-size: 0.9rem; margin-bottom: 16px; }
  .toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }
  select, button {
    background: #0f172a; color: var(--text); border: 1px solid var(--border);
    padding: 8px 12px; border-radius: 8px; cursor: pointer; font-size: 0.9rem;
  }
  button:hover { border-color: var(--accent); }
  button.primary { background: #0284c7; border-color: #0284c7; font-weight: 600; }
  button.primary:hover { background: #0369a1; }
  .grid-wrap { display: inline-grid; gap: 6px; background: #0b1220; padding: 14px; border-radius: 12px; }
  .cell {
    width: 48px; height: 48px; border-radius: 8px; display: flex; align-items: center;
    justify-content: center; font-size: 1.4rem; user-select: none; cursor: pointer;
    background: #1e293b; border: 1px solid #334155; transition: transform 0.08s;
  }
  .cell:hover { transform: scale(1.04); border-color: var(--accent); }
  .cell.tree { background: #14532d; border-color: var(--tree); cursor: default; }
  .cell.tent { background: #78350f; border-color: var(--tent); }
  .cell.cross { background: #1e293b; color: #64748b; font-size: 1rem; font-weight: 700; }
  .cell.conflict { background: #7f1d1d !important; border-color: var(--bad) !important; }
  .clue {
    width: 48px; height: 48px; display: flex; align-items: center; justify-content: center;
    font-weight: 700; font-size: 1.05rem; color: var(--muted); border-radius: 8px;
  }
  .clue.ok { color: var(--ok); }
  .clue.bad { color: var(--bad); }
  .status { margin-top: 14px; padding: 10px 14px; border-radius: 8px; background: #0f172a; font-weight: 600; }
  .status.solved { background: #14532d; color: #bbf7d0; }
  .status.bad { background: #7f1d1d; color: #fecaca; }
  table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 0.88rem; }
  th, td { text-align: left; padding: 8px 6px; border-bottom: 1px solid var(--border); }
  th { color: var(--muted); font-weight: 600; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 99px; font-size: 0.78rem; background: #0284c7; }
</style>
</head>
<body>
<div class="app">
  <div class="card">
    <h1>Tents & Trees — DAA Lab</h1>
    <div class="sub">Click a cell to cycle: Empty → ⛺ Tent → ✕ Grass. Match row/col clues; tents cannot touch even diagonally.</div>
    <div class="toolbar">
      <select id="presetSelect" onchange="loadPreset(this.value)">
        <option value="default_8x8">Your 8×8 Puzzle (tents_game.py)</option>
        <option value="easy_6x6">6×6 Easy (7 Trees)</option>
      </select>
      <button onclick="resetBoard()">Reset</button>
      <button onclick="getHint()">Hint</button>
      <button class="primary" onclick="runSolve('bt')">Solve: Backtracking</button>
      <button class="primary" onclick="runSolve('bnb')">Solve: B&B (Pruned)</button>
    </div>
    <div id="grid" class="grid-wrap"></div>
    <div id="statusBar" class="status">Loading puzzle...</div>
  </div>

  <div class="card">
    <h1>Algorithm Comparison</h1>
    <div class="sub">Backtracking (DFS) vs Branch & Bound (MRV + Capacity Bounds)</div>
    <button class="primary" style="width:100%; margin-bottom:12px;" onclick="runCompare()">Run BT vs B&B Benchmark</button>
    <div id="compareBox" style="color: var(--muted); font-size: 0.9rem;">
      Click the button above to compare nodes visited, pruned branches, and runtime in Python.
    </div>
  </div>
</div>

<script>
let state = null;
let animTimer = null;

async function api(action, payload = {}) {
  const res = await fetch('/api/' + action, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return res.json();
}

function stopAnim() {
  if (animTimer) { clearInterval(animTimer); animTimer = null; }
}

async function loadPreset(presetId) {
  stopAnim();
  state = await api('load', { preset: presetId });
  render();
}

async function resetBoard() {
  if (!state) return;
  await loadPreset(state.preset || 'default_8x8');
}

async function cellClick(r, c) {
  stopAnim();
  state = await api('move', {
    board: state.board, trees: state.trees,
    row_clues: state.row_clues, col_clues: state.col_clues, r, c
  });
  render();
}

async function getHint() {
  stopAnim();
  const h = await api('hint', {
    board: state.board, trees: state.trees,
    row_clues: state.row_clues, col_clues: state.col_clues
  });
  if (h.found) {
    state.board[h.r][h.c] = 1;
    state = await api('move', {
      board: state.board, trees: state.trees,
      row_clues: state.row_clues, col_clues: state.col_clues, r: h.r, c: h.c
    });
    // Set directly to tent (1)
    state.board[h.r][h.c] = 1;
    state = await api('move', {
      board: state.board, trees: state.trees,
      row_clues: state.row_clues, col_clues: state.col_clues, r: h.r, c: h.c
    });
    // Re-evaluate cleanly
    state.board[h.r][h.c] = 0;
    await cellClick(h.r, h.c);
  }
}

async function runSolve(algo) {
  stopAnim();
  const res = await api('solve', {
    trees: state.trees, row_clues: state.row_clues, col_clues: state.col_clues, algo
  });
  if (res.status !== 'SOLVED') {
    document.getElementById('statusBar').textContent = `Solver status: ${res.status} (${res.nodes} nodes)`;
    return;
  }
  let idx = 0;
  animTimer = setInterval(async () => {
    state.board = res.snapshots[idx];
    // Recompute counts/status for final frame
    if (idx === res.snapshots.length - 1) {
      stopAnim();
      state.board = res.snapshots[idx];
      // Evaluate final board
      const evalRes = await api('move', {
        board: state.board, trees: state.trees,
        row_clues: state.row_clues, col_clues: state.col_clues, r: state.trees[0][0], c: state.trees[0][1]
      });
      state = evalRes;
      render();
      document.getElementById('statusBar').textContent =
        `SOLVED by ${res.name} in ${res.time_ms} ms (${res.nodes} nodes, ${res.pruned} pruned)`;
    } else {
      render();
    }
    idx++;
  }, 140);
}

async function runCompare() {
  const box = document.getElementById('compareBox');
  box.textContent = 'Running solvers in Python...';
  const res = await api('compare', {
    trees: state.trees, row_clues: state.row_clues, col_clues: state.col_clues
  });
  box.innerHTML = `
    <table>
      <tr><th>Algorithm</th><th>Nodes</th><th>Pruned</th><th>Time</th></tr>
      <tr><td>Backtracking</td><td>${res.bt.nodes}</td><td>${res.bt.pruned}</td><td>${res.bt.time_ms} ms</td></tr>
      <tr><td>B&B (MRV)</td><td>${res.bnb.nodes}</td><td>${res.bnb.pruned}</td><td>${res.bnb.time_ms} ms</td></tr>
    </table>
    <p style="margin-top:12px;">Node Reduction: <span class="badge">${res.reduction_pct}%</span></p>
  `;
}

function render() {
  const grid = document.getElementById('grid');
  grid.style.gridTemplateColumns = `repeat(${state.cols + 1}, 48px)`;
  grid.innerHTML = '';
  const conflictSet = new Set(state.conflicts.map(([r, c]) => `${r},${c}`));

  for (let r = 0; r < state.rows; r++) {
    for (let c = 0; c < state.cols; c++) {
      const val = state.board[r][c];
      const div = document.createElement('div');
      div.className = 'cell';
      if (val === -1) { div.classList.add('tree'); div.textContent = '🌲'; }
      else if (val === 1) { div.classList.add('tent'); div.textContent = '⛺'; }
      else if (val === 2) { div.classList.add('cross'); div.textContent = '✕'; }
      if (conflictSet.has(`${r},${c}`)) div.classList.add('conflict');
      if (val !== -1) div.onclick = () => cellClick(r, c);
      grid.appendChild(div);
    }
    const rClue = document.createElement('div');
    rClue.className = 'clue';
    rClue.textContent = `${state.row_counts[r]}/${state.row_clues[r]}`;
    if (state.row_counts[r] === state.row_clues[r]) rClue.classList.add('ok');
    if (state.row_counts[r] > state.row_clues[r]) rClue.classList.add('bad');
    grid.appendChild(rClue);
  }

  for (let c = 0; c < state.cols; c++) {
    const cClue = document.createElement('div');
    cClue.className = 'clue';
    cClue.textContent = `${state.col_counts[c]}/${state.col_clues[c]}`;
    if (state.col_counts[c] === state.col_clues[c]) cClue.classList.add('ok');
    if (state.col_counts[c] > state.col_clues[c]) cClue.classList.add('bad');
    grid.appendChild(cClue);
  }
  grid.appendChild(document.createElement('div'));

  const bar = document.getElementById('statusBar');
  bar.className = 'status';
  if (state.solved) {
    bar.classList.add('solved');
    bar.textContent = 'SOLVED! All trees paired and all clues matched.';
  } else if (state.rule_broken) {
    bar.classList.add('bad');
    bar.textContent = 'Rule broken: touching tents or clue exceeded.';
  } else {
    bar.textContent = `Paired trees: ${state.matched_count} / ${state.total_trees}`;
  }
}

loadPreset('default_8x8');
</script>
</body>
</html>
"""


class TentsHTTPHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def _send_json(self, status: int, data: Dict[str, Any]) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/" or path == "/index.html":
            body = HTML_UI.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/health":
            self._send_json(HTTPStatus.OK, dispatch_action("health", {}))
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if not path.startswith("/api/"):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
            return
        action = path[len("/api/"):].strip("/")
        t0 = time.perf_counter()
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > MAX_BODY_BYTES:
                raise ValueError("Invalid body size.")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            payload = json.loads(raw.decode("utf-8")) if raw else {}
            result = dispatch_action(action, payload)
            print(f"[TENTS-API] {action:<10} -> 200 OK ({(time.perf_counter() - t0)*1000:6.2f} ms)", flush=True)
            self._send_json(HTTPStatus.OK, result)
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})


def main() -> None:
    parser = argparse.ArgumentParser(description="Tents & Trees — Python DAA Lab Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), TentsHTTPHandler)
    url = f"http://{args.host}:{args.port}"
    print("=" * 60)
    print("  TENTS & TREES // PYTHON DAA LAB (Backtracking & B&B)")
    print(f"  Open in Chrome : {url}/")
    print("  Press Ctrl+C to stop.")
    print("=" * 60, flush=True)
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()