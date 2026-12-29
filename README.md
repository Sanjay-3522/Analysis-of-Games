# Tents Puzzle — Graph Modeling & Backtracking Solver

## Overview

This project takes **Tents**, a logic puzzle from Simon Tatham's Portable
Puzzle Collection, and studies it as a problem in algorithms and data
structures. We model the puzzle as a graph, design a backtracking algorithm
to solve it using that graph, analyze the algorithm's time and space
complexity, and demonstrate everything with a working, playable version of
the game.

## About the Puzzle

Tents is played on a grid containing a number of trees. The goal is to place
one tent next to each tree, following three rules:

1. Every tree must have exactly one tent in an adjacent cell (up, down,
   left, or right — not diagonal).
2. No two tents may touch each other, even diagonally.
3. Each row and column has a number telling you exactly how many tents it
   must contain.

A unique solution always exists for a well-formed puzzle. What makes it
interesting for this project is that it's a natural fit for two classic
algorithmic ideas: representing the puzzle's rules as a **graph**, and
searching for a solution with **backtracking**.

## What We Did

- **Modeled the puzzle as a graph.** Trees and candidate tent positions
  become nodes. Edges capture which cells each tree could place a tent in,
  and which pairs of cells conflict with each other (because tents can't
  touch). Row and column rules are represented as constraints over groups
  of nodes.
- **Designed a backtracking algorithm** that uses this graph to search for
  a valid placement of all tents, trying candidates one at a time,
  undoing choices that lead to a dead end, and intelligently picking the
  most constrained tree first to cut down unnecessary work.
- **Analyzed the algorithm's complexity**, looking at how its running time
  and memory use scale with the size of the puzzle, and how much the
  pruning and heuristics actually help in practice versus a brute-force
  search.
- **Built and ran a working demo**, both the original game (compiled from
  source on Linux) and a custom visualization that runs our own
  backtracking algorithm on the puzzle and shows it solving the puzzle
  step by step.

## Team

| Member | Contribution |
|---|---|
| Pawish | Graph model of the puzzle |
| Nisanth | Backtracking algorithm |
| Badhri | Complexity analysis |
| Sanjay | Environment setup, working demo, repository structure |

## Repository Contents

- `graph-model/` — how the puzzle is represented as a graph
- `backtracking/` — the algorithm that solves it, with pseudocode and code
- `complexity-analysis/` — time and space complexity analysis
- `puzzle-source/` — the original game, set up to run locally
- `demo/` — a working demo of the algorithm solving the puzzle

## Why This Approach

Backtracking is a natural choice for puzzles like this because the problem
has a small number of rules that are easy to check locally, but a large
number of possible tent placements overall. Rather than checking every
possible arrangement, backtracking builds up a solution piece by piece and
abandons a partial attempt as soon as it's clear it can't succeed — which
is exactly what the graph model (cells, conflicts, and constraints) is
there to make efficient.
abandons a partial attempt as soon as it's clear it can't succeed — which
is exactly what the graph model (cells, conflicts, and constraints) is
there to make efficient.
