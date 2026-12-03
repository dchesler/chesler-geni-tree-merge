import os
import re
from collections import defaultdict, deque
import networkx as nx
from gedcom_io import parse_gedcom, group_level1_blocks

INPUT_DIR = r"D:\Program Files XP\Genealogy\GeniRobertDownloads.2026\ToMergeAI"
MASTER_GED = os.path.join(INPUT_DIR, "merged_geni_master.ged")
REPORT_TXT = os.path.join(INPUT_DIR, "dual_relationships_report.txt")
LOOPS_DOT = os.path.join(INPUT_DIR, "relationship_loops.dot")

def get_indi_meta(blocks):
    name = "Unknown"
    byear = ""
    sex = "U"
    for b in blocks:
        l0 = b[0]
        if l0.startswith("1 NAME ") and name == "Unknown":
            name = l0[7:].replace("/", "").strip()
        elif l0.startswith("1 SEX "):
            sex = l0[6:].strip()[:1].upper()
        elif l0.startswith("1 BIRT"):
            for sub in b[1:]:
                if sub.startswith("2 DATE ") and not byear:
                    m = re.search(r"\b(1[6789]\d{2}|20[012]\d)\b", sub[7:])
                    if m:
                        byear = m.group(1)
    return name, byear, sex

def rel_label(edge_type, sex):
    if edge_type == "parent":
        return "father" if sex == "M" else ("mother" if sex == "F" else "parent")
    if edge_type == "child":
        return "son" if sex == "M" else ("daughter" if sex == "F" else "child")
    if edge_type == "spouse":
        return "husband" if sex == "M" else ("wife" if sex == "F" else "spouse")
    if edge_type == "sibling":
        return "brother" if sex == "M" else ("sister" if sex == "F" else "sibling")
    return edge_type

def main():
    records = parse_gedcom(MASTER_GED)
    indis = {}
    fams = {}
    for r in records:
        if r["tag"] == "INDI":
            indis[r["xref"]] = get_indi_meta(group_level1_blocks(r["lines"]))
        elif r["tag"] == "FAM":
            blocks = group_level1_blocks(r["lines"])
            h = next((f"@{b[0].split('@')[1]}@" for b in blocks if b[0].startswith("1 HUSB @")), None)
            w = next((f"@{b[0].split('@')[1]}@" for b in blocks if b[0].startswith("1 WIFE @")), None)
            c = [f"@{b[0].split('@')[1]}@" for b in blocks if b[0].startswith("1 CHIL @")]
            fams[r["xref"]] = (h, w, c)

    G = nx.Graph()
    edge_kind = {}
    for ix, (name, byear, sex) in indis.items():
        G.add_node(ix)

    for fx, (h, w, children) in fams.items():
        if h and w and h in indis and w in indis:
            G.add_edge(h, w)
            edge_kind[(h, w)] = "spouse"
            edge_kind[(w, h)] = "spouse"
        parents = [p for p in (h, w) if p and p in indis]
        for p in parents:
            for ch in children:
                if ch in indis and p != ch:
                    G.add_edge(p, ch)
                    edge_kind[(p, ch)] = "child"
                    edge_kind[(ch, p)] = "parent"
        for i in range(len(children)):
            for j in range(i + 1, len(children)):
                c1, c2 = children[i], children[j]
                if c1 in indis and c2 in indis and c1 != c2:
                    G.add_edge(c1, c2)
                    edge_kind[(c1, c2)] = "sibling"
                    edge_kind[(c2, c1)] = "sibling"

    # Find root user ("Robert")
    root_ix = next((ix for ix, (nm, _, _) in indis.items() if "robert" in nm.lower() and "cord" in nm.lower()), None)
    if not root_ix:
        root_ix = next((ix for ix, (nm, _, _) in indis.items() if nm.lower().startswith("robert")), None)

    raw_cycles = [c for c in nx.cycle_basis(G) if len(c) >= 3]
    # Deduplicate cycles by frozenset of nodes
    seen_sets = set()
    clean_cycles = []
    for cyc in raw_cycles:
        fs = frozenset(cyc)
        if fs not in seen_sets:
            seen_sets.add(fs)
            clean_cycles.append(cyc)

    # Sort smallest loops first so compact family loops appear at top
    clean_cycles.sort(key=len)

    report_lines = []
    dot_lines = [
        "digraph RelationshipLoops {",
        '  rankdir=LR;',
        '  compound=true;',
        '  nodesep=0.35;',
        '  ranksep=0.65;',
        '  fontname="Segoe UI";',
        '  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=10];',
        '  edge [fontname="Segoe UI", fontsize=9];',
    ]

    def node_label(ix):
        nm, yr, _ = indis.get(ix, ("Unknown", "", "U"))
        return f"{nm} ({yr})" if yr else nm

    def node_color(ix):
        _, _, sex = indis.get(ix, ("", "", "U"))
        if sex == "M":
            return "#dceeff", "#4a86c5"
        if sex == "F":
            return "#fde2e8", "#c55a75"
        return "#f2f2f2", "#888888"

    for idx, cyc in enumerate(clean_cycles, start=1):
        # Build readable sentence
        parts = []
        for i in range(len(cyc)):
            u = cyc[i]
            v = cyc[(i + 1) % len(cyc)]
            ek = edge_kind.get((u, v), "related to")
            _, _, vsex = indis.get(v, ("", "", "U"))
            parts.append(f"{rel_label(ek, vsex)} [{indis[v][0]}]")
        summary = f"Loop #{idx} ({len(cyc)} people): {indis[cyc[0]][0]} -> " + " -> ".join(parts)
        report_lines.append(summary)
        print(f"  * {summary}")

        dot_lines.append(f'  subgraph cluster_loop_{idx} {{')
        dot_lines.append(f'    label="Loop #{idx} ({len(cyc)} people)";')
        dot_lines.append('    style="rounded"; color="#cccccc"; fontsize=11;')

        # Prefix node IDs per cluster so loops stack cleanly without cross-tangling
        for u in cyc:
            fill, border = node_color(u)
            lbl = node_label(u).replace('"', '\\"')
            dot_lines.append(f'    "L{idx}_{u}" [label="{lbl}", fillcolor="{fill}", color="{border}"];')

        for i in range(len(cyc)):
            u = cyc[i]
            v = cyc[(i + 1) % len(cyc)]
            ek = edge_kind.get((u, v), "")
            dot_lines.append(f'    "L{idx}_{u}" -> "L{idx}_{v}" [label="{ek}", color="#1f5a99"];')

        # Shortest path from root user to nearest person in this loop
        if root_ix and root_ix not in cyc:
            best_path = None
            for target in cyc:
                if nx.has_path(G, root_ix, target):
                    p = nx.shortest_path(G, root_ix, target)
                    if best_path is None or len(p) < len(best_path):
                        best_path = p
            if best_path and len(best_path) >= 2:
                for k in range(len(best_path) - 1):
                    a, b = best_path[k], best_path[k + 1]
                    na = f"L{idx}_{a}"
                    nb = f"L{idx}_{b}"
                    if a not in cyc:
                        fill, border = node_color(a)
                        lbl = node_label(a).replace('"', '\\"')
                        dot_lines.append(f'    "{na}" [label="{lbl}", fillcolor="#f7f7f7", color="#aaaaaa"];')
                    ek = edge_kind.get((a, b), "")
                    dot_lines.append(f'    "{na}" -> "{nb}" [label="{ek}", style=dashed, color="#777777"];')

        dot_lines.append("  }")

    dot_lines.append("}")
    with open(REPORT_TXT, "w", encoding="utf-8") as f:
        f.write("\n".join(report_lines) + "\n")
    with open(LOOPS_DOT, "w", encoding="utf-8") as f:
        f.write("\n".join(dot_lines) + "\n")
    print(f"[Step 4] DONE! Saved {len(clean_cycles)} stacked horizontal loop(s).")

if __name__ == "__main__":
    main()

