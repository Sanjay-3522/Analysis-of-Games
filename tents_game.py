"""Tents puzzle graph game.  Needs: pip install networkx matplotlib scipy"""
from itertools import combinations
import networkx as nx
import matplotlib.pyplot as plt

# (row, col), starting at 1 from the top left
TREES = [(1,3),(1,8),(2,1),(3,3),(3,5),(5,1),(5,2),(5,7),(7,2),(7,6),(8,4),(8,5)]
ROWS = [2,1,0,4,0,2,1,2]
COLS = [2,2,1,2,1,2,1,1]

def beside(a, b):          # up, down, left, right
    return abs(a[0]-b[0]) + abs(a[1]-b[1]) == 1

def touching(a, b):        # includes diagonals
    return max(abs(a[0]-b[0]), abs(a[1]-b[1])) == 1

def cell(v):
    return f"{v[0]},{v[1]}"

# Candidate tent cells
cells = [(r, c) for r in range(1, len(ROWS)+1) for c in range(1, len(COLS)+1)
         if (r, c) not in TREES and ROWS[r-1] and COLS[c-1]
         and any(beside((r, c), t) for t in TREES)]

G = nx.Graph()
for i, t in enumerate(TREES, 1):
    G.add_node(f"T{i}", kind="tree")
    for v in cells:
        if beside(t, v):
            G.add_edge(f"T{i}", cell(v), kind="pairing")
for a, b in combinations(cells, 2):
    if touching(a, b):
        G.add_edge(cell(a), cell(b), kind="conflict")
for v in cells:
    G.nodes[cell(v)]["kind"] = "cell"
    for name, need in ((f"R{v[0]}", ROWS[v[0]-1]), (f"C{v[1]}", COLS[v[1]-1])):
        G.add_node(name, kind="count", need=need)
        G.add_edge(name, cell(v), kind="member")

pos = nx.kamada_kawai_layout(G)
state = {cell(v): 0 for v in cells}        # 0 empty, 1 tent, 2 crossed out
fig, ax = plt.subplots(figsize=(12, 9))

def of(kind):
    return [n for n, d in G.nodes(data=True) if d["kind"] == kind]

def linked(n, kind):
    return [m for m in G[n] if G[n][m]["kind"] == kind]

def matching():
    """Give each tree its own tent where possible: {tent: tree}."""
    match = {}
    def assign(t, seen):
        for v in linked(t, "pairing"):
            if state[v] == 1 and v not in seen:
                seen.add(v)
                if v not in match or assign(match[v], seen):
                    match[v] = t
                    return True
        return False
    for t in of("tree"):
        assign(t, set())
    return match

def draw():
    ax.clear()
    match = matching()
    placed = {n: sum(state[v] for v in linked(n, "member") if state[v] == 1) for n in of("count")}
    bad = any(placed[n] > G.nodes[n]["need"] for n in placed)
    for a, b, d in G.edges(data=True):
        style, colour, width = {"pairing": ("solid", "#888", 2), "conflict": ("dashed", "#e0662f", 1.5),
                                "member": ("dotted", "#b9a7e0", 1)}[d["kind"]]
        if d["kind"] == "conflict" and state[a] == 1 and state[b] == 1:
            colour, width, bad = "red", 5, True
        if d["kind"] == "pairing" and (match.get(a) == b or match.get(b) == a):
            colour, width = "#1d6fd6", 5
        nx.draw_networkx_edges(G, pos, edgelist=[(a, b)], style=style, edge_color=colour, width=width, ax=ax)
    def nodes(names, shape, colours):
        nx.draw_networkx_nodes(G, pos, nodelist=names, node_shape=shape, node_color=colours, node_size=600, ax=ax)
    nodes(of("tree"), "s", ["#5b9bea" if t in match.values() else "#7fd08a" for t in of("tree")])
    nodes(list(state), "o", [("#fff3d6", "#ffa500", "#999999")[s] for s in state.values()])
    nodes(of("count"), "D", ["red" if placed[n] > G.nodes[n]["need"] else
                             "#9ad3a4" if placed[n] == G.nodes[n]["need"] else "#cfc3ee" for n in of("count")])
    labels = {n: n for n in G}
    for v in state:
        if state[v] == 2:
            labels[v] = "X"
    for n in placed:
        labels[n] = f"{n}\n{placed[n]}/{G.nodes[n]['need']}"
    nx.draw_networkx_labels(G, pos, labels, font_size=8, ax=ax)
    won = (not bad and len(match) == len(TREES) == list(state.values()).count(1)
           and all(placed[n] == G.nodes[n]["need"] for n in placed))
    ax.set_title("SOLVED!" if won else "Click a circle: tent / X / empty" + ("   (rule broken)" if bad else ""))
    ax.axis("off")
    fig.canvas.draw_idle()

def click(event):
    if event.inaxes != ax:
        return
    def dist(v):
        x, y = ax.transData.transform(pos[v])
        return (x - event.x) ** 2 + (y - event.y) ** 2
    v = min(state, key=dist)
    if dist(v) <= (fig.dpi * 0.2) ** 2:
        state[v] = (state[v] + 1) % 3
        draw()

if __name__ == "__main__":
    fig.canvas.mpl_connect("button_press_event", click)
    draw()
    plt.tight_layout()
    plt.show()
