import re

def extract_metadata(records):
    years, sex, fam_parents = {}, {}, {}
    for rec in records:
        xref = rec["xref"]
        if not xref:
            continue
        yr = None
        mode = None
        if rec["tag"] == "FAM":
            husb, wife = None, None
            for l in rec["lines"]:
                if l.startswith("1 HUSB @"):
                    husb = f"@{l.split('@')[1]}@"
                elif l.startswith("1 WIFE @"):
                    wife = f"@{l.split('@')[1]}@"
                elif l.startswith("1 MARR"):
                    mode = "MARR"
                elif l.startswith("1 "):
                    mode = None
                elif l.startswith("2 DATE ") and mode == "MARR" and yr is None:
                    m = re.search(r"\b(\d{4})\b", l[7:])
                    if m:
                        yr = int(m.group(1))
            fam_parents[xref] = (husb, wife)
        elif rec["tag"] == "INDI":
            for l in rec["lines"]:
                if l.startswith("1 SEX "):
                    sex[xref] = l[6:].strip()
                elif l.startswith("1 BIRT"):
                    mode = "BIRT"
                elif l.startswith("1 "):
                    mode = None
                elif l.startswith("2 DATE ") and mode == "BIRT" and yr is None:
                    m = re.search(r"\b(\d{4})\b", l[7:])
                    if m:
                        yr = int(m.group(1))
        if yr:
            years[xref] = yr
    return years, sex, fam_parents

def clean_edge_label(role_a, role_b):
    a = (role_a or "").replace(" in", "")
    b = (role_b or "").replace(" in", "")
    mapping = {
        ("child", "child"): "siblings",
        ("child", "husband"): "child-father",
        ("child", "wife"): "child-mother",
        ("husband", "child"): "father-child",
        ("wife", "child"): "mother-child",
        ("husband", "wife"): "spouses",
        ("wife", "husband"): "spouses",
    }
    return mapping.get((a, b), f"{a}-{b}")

def format_person_chain(path, names):
    steps = [names.get(path[0][0], path[0][0])]
    for i in range(1, len(path) - 1, 2):
        lbl = clean_edge_label(path[i][1], path[i + 1][1])
        next_person = path[i + 1][0]
        steps.append(f"--[{lbl}]--> {names.get(next_person, next_person)}")
    return " ".join(steps)

def reverse_bipartite_path(path, adj):
    rev = [(path[-1][0], None)]
    for i in range(len(path) - 1, 0, -1):
        prev_node, curr_node = path[i - 1][0], path[i][0]
        role = next(r for nxt, r in adj[curr_node] if nxt == prev_node)
        rev.append((prev_node, role))
    return rev

def describe_hop(role_a, fam_xref, role_b, sex_b, fam_parents, names):
    p, c = (role_a or "").replace(" in", ""), (role_b or "").replace(" in", "")
    is_f = (sex_b == "F")
    if p in ("husband", "wife") and c in ("husband", "wife"):
        return "wife" if is_f else "husband"
    if p in ("husband", "wife") and c == "child":
        return "daughter" if is_f else "son"
    if p == "child" and c in ("husband", "wife"):
        return "mother" if is_f else "father"
    if p == "child" and c == "child":
        husb, wife = fam_parents.get(fam_xref, (None, None))
        if husb and wife:
            sib_word = "sister" if is_f else "brother"
            return f"{sib_word} (both children of {names[husb]} & {names[wife]})"
        side = "paternal" if husb else ("maternal" if wife else "")
        sib_word = "half-sister" if is_f else "half-brother"
        return f"{side} {sib_word}".strip()
    return f"{p}-{c}"

def summarize_loop_verbiage(closed_loop, adj, names, years, sex, fam_parents):
    indi_indices = list(range(0, len(closed_loop) - 1, 2))
    anchor_idx = max(
        indi_indices,
        key=lambda i: (years.get(closed_loop[i][0], 0), years.get(closed_loop[i + 1][0], 0))
    )
    base = closed_loop[:-1]
    rotated = base[anchor_idx:] + base[:anchor_idx] + [base[anchor_idx]]
    anchor_xref = rotated[0][0]
    anchor_name = names[anchor_xref]
    pronoun = "her" if sex.get(anchor_xref) == "F" else ("his" if sex.get(anchor_xref) == "M" else "their")

    hops = []
    for i in range(0, len(rotated) - 1, 2):
        p1, fam_xref, p2 = rotated[i][0], rotated[i + 1][0], rotated[i + 2][0]
        r1 = next(r for nxt, r in adj[p1] if nxt == fam_xref)
        r2 = next(r for nxt, r in adj[fam_xref] if nxt == p2)
        hops.append((p2, describe_hop(r1, fam_xref, r2, sex.get(p2, "U"), fam_parents, names)))

    chain_words, i = [], 0
    while i < len(hops):
        if i + 2 < len(hops) and hops[i][1] in ("father", "mother") and hops[i + 1][1].startswith(("sister", "brother")) and hops[i + 2][1] in ("son", "daughter"):
            chain_words.append(f"first cousin [{names[hops[i + 2][0]]}] (children of siblings {names[hops[i][0]]} & {names[hops[i + 1][0]]})")
            i += 3
        elif i + 1 < len(hops) and hops[i][1] in ("father", "mother") and hops[i + 1][1].startswith(("sister", "brother")):
            idiom = "aunt" if hops[i + 1][1].startswith("sister") else "uncle"
            chain_words.append(f"{idiom} [{names[hops[i + 1][0]]}]")
            i += 2
        elif i + 1 < len(hops) and hops[i][1] in ("father", "mother") and hops[i + 1][1] in ("son", "daughter"):
            side = "paternal" if hops[i][1] == "father" else "maternal"
            idiom = "half-sister" if hops[i + 1][1] == "daughter" else "half-brother"
            chain_words.append(f"{side} {idiom} [{names[hops[i + 1][0]]}]")
            i += 2
        else:
            chain_words.append(f"{hops[i][1]} [{names[hops[i][0]]}]")
            i += 1

    last_rel = hops[-1][1]
    if last_rel in ("husband", "wife") and len(chain_words) >= 2:
        via_path = f"{pronoun} " + "'s ".join(chain_words[:-1])
        return f"{anchor_name} married {via_path} (closing this loop)."
    via_path = f"{pronoun} " + "'s ".join(chain_words)
    return f"{anchor_name} is also {via_path}."

def write_loops_dot(dot_path, loop_summaries, names, sex, years, anchor_xref):
    with open(dot_path, "w", encoding="utf-8") as out:
        out.write("digraph RelationshipLoops {\n")
        out.write('  graph [rankdir=TB, splines=polyline, nodesep=0.35, ranksep=0.55, fontname="Segoe UI"];\n')
        out.write('  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=10, margin="0.12,0.06"];\n')
        out.write('  edge [fontname="Segoe UI", fontsize=8];\n\n')

        prev_cluster_anchor = None

        for seq_idx, (_, _, members, stem, closed_loop, verbiage) in enumerate(loop_summaries, start=1):
            loop_set = set(members)
            # Build ordered left-to-right path starting at David (anchor_xref)
            ordered_xrefs = []
            for n, _ in stem:
                if n.startswith("@I") and n not in ordered_xrefs:
                    ordered_xrefs.append(n)
            # Rotate closed_loop to start where stem enters the loop (or at anchor_xref if David is in the loop)
            loop_indis = [n for n, _ in closed_loop[:-1] if n.startswith("@I")]
            entry = ordered_xrefs[-1] if ordered_xrefs and ordered_xrefs[-1] in loop_indis else (anchor_xref if anchor_xref in loop_indis else loop_indis[0])
            if entry in loop_indis:
                cut = loop_indis.index(entry)
                loop_indis = loop_indis[cut:] + loop_indis[:cut]
            for n in loop_indis:
                if n not in ordered_xrefs:
                    ordered_xrefs.append(n)

            out.write(f"  subgraph cluster_loop_{seq_idx} {{\n")
            out.write(f'    label="Loop #{seq_idx}: {verbiage.replace(chr(34), chr(39))}";\n')
            out.write('    labeljust="l";\n')
            out.write('    style="rounded,filled"; fillcolor="#fafafa"; color="#cccccc"; fontsize=11;\n')

            row_ids = []
            for nx in ordered_xrefs:
                nid = f"L{seq_idx}_{nx.strip('@')}"
                row_ids.append(nid)
                yr = f" ({years[nx]})" if nx in years else ""
                lbl = f"{names[nx]}{yr}".replace('"', '\\"')
                if nx == anchor_xref or nx in ("@I5630138687570101680@", "@I5630264564250081239@"):
                    fill, bord = "#fff2b2", "#d48806"
                elif nx in loop_set:
                    fill, bord = ("#ffe4ec", "#d96b8a") if sex.get(nx) == "F" else ("#dceeff", "#5b9bd5")
                else:
                    fill, bord = "#f0f0f0", "#999999"
                out.write(f'    {nid} [label="{lbl}", fillcolor="{fill}", color="{bord}"];\n')

            if len(row_ids) > 1:
                out.write(f"    {{ rank=same; {' '.join(row_ids)} }}\n")
                # Enforce strict left-to-right order starting with David
                out.write(f"    {' -> '.join(row_ids)} [style=invis, weight=100];\n")

            for i in range(0, len(stem) - 1, 2):
                u, v = f"L{seq_idx}_{stem[i][0].strip('@')}", f"L{seq_idx}_{stem[i+2][0].strip('@')}"
                lbl = clean_edge_label(stem[i+1][1], stem[i+2][1])
                out.write(f'    {u} -> {v} [style=dashed, color="#888888", label="{lbl}", constraint=false];\n')

            for i in range(0, len(closed_loop) - 1, 2):
                u, v = f"L{seq_idx}_{closed_loop[i][0].strip('@')}", f"L{seq_idx}_{closed_loop[i+2][0].strip('@')}"
                lbl = clean_edge_label(closed_loop[i+1][1], closed_loop[i+2][1])
                out.write(f'    {u} -> {v} [color="#1d5fa7", penwidth=2.2, xlabel="{lbl}", constraint=false];\n')

            first_node = row_ids[0]
            out.write("  }\n\n")

            if prev_cluster_anchor:
                out.write(f"  {prev_cluster_anchor} -> {first_node} [style=invis, weight=100];\n")
            prev_cluster_anchor = first_node

        out.write("}\n")
