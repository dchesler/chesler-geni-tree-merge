from errata_loader import get_highlight_ids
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
                if nx == anchor_xref or nx.strip("@") in get_highlight_ids():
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

# --- Multi-Apex Ancestor Detection & Compressed Cousin-Degree Summary ---

def _clean_nm(nm):
    return re.sub(r"\s+", " ", str(nm)).strip()

def _ordinal(n):
    if 11 <= (n % 100) <= 13:
        return f"{n}th"
    return f"{n}{['th', 'st', 'nd', 'rd', 'th'][min(n % 10, 4)]}"

def _removed_str(r):
    if r == 0:
        return ""
    return " once removed" if r == 1 else (" twice removed" if r == 2 else f" {r}x removed")

def _direct_desc_term(steps, sx):
    if steps == 1:
        return "son" if sx == "M" else ("daughter" if sx == "F" else "child")
    if steps == 2:
        return "grandson" if sx == "M" else ("granddaughter" if sx == "F" else "grandchild")
    greats = "great-" * (steps - 2)
    base = "grandson" if sx == "M" else ("granddaughter" if sx == "F" else "grandchild")
    return f"{greats}{base}"

def _direct_anc_term(steps, sx):
    if steps == 1:
        return "father" if sx == "M" else ("mother" if sx == "F" else "parent")
    if steps == 2:
        return "grandfather" if sx == "M" else ("grandmother" if sx == "F" else "grandparent")
    greats = "great-" * (steps - 2)
    base = "grandfather" if sx == "M" else ("grandmother" if sx == "F" else "grandparent")
    return f"{greats}{base}"

def _blood_relation_label(up_steps, down_steps, sx, shared_parents_str=""):
    if up_steps == 0 and down_steps == 0:
        return "same person"
    if up_steps == 0:
        return _direct_desc_term(down_steps, sx)
    if down_steps == 0:
        return _direct_anc_term(up_steps, sx)
    if up_steps == 1 and down_steps == 1:
        lbl = "brother" if sx == "M" else ("sister" if sx == "F" else "sibling")
        return f"{lbl} ({shared_parents_str})" if shared_parents_str else lbl
    if up_steps == 1 and down_steps >= 2:
        base = "nephew" if sx == "M" else ("niece" if sx == "F" else "niece/nephew")
        return f"{'great-' * (down_steps - 2)}{base}"
    if down_steps == 1 and up_steps >= 2:
        base = "uncle" if sx == "M" else ("aunt" if sx == "F" else "aunt/uncle")
        return f"{'great-' * (up_steps - 2)}{base}"
    degree = min(up_steps, down_steps) - 1
    removed = abs(up_steps - down_steps)
    base = f"{_ordinal(degree)} cousin{_removed_str(removed)}"
    return f"{base} ({shared_parents_str})" if (degree == 1 and removed == 0 and shared_parents_str) else base

def extract_person_steps(closed_loop, adj, names, sex, fam_parents):
    steps = []
    for i in range(0, len(closed_loop) - 2, 2):
        u = closed_loop[i][0]
        fam = closed_loop[i + 1][0]
        v = closed_loop[i + 2][0]
        parents = set(fam_parents.get(fam, ()))
        u_par, v_par = u in parents, v in parents
        if u_par and v_par:
            steps.append((u, "spouses", v, ""))
        elif not u_par and not v_par:
            p_names = " & ".join(_clean_nm(names.get(p, p)) for p in fam_parents.get(fam, ()) if p and "unknown" not in str(names.get(p, "")).lower())
            steps.append((u, "siblings", v, f"children of {p_names}" if p_names else ""))
        elif u_par and not v_par:
            rel = "father-child" if sex.get(u) == "M" else ("mother-child" if sex.get(u) == "F" else "parent-child")
            steps.append((u, rel, v, ""))
        else:
            rel = "child-father" if sex.get(v) == "M" else ("child-mother" if sex.get(v) == "F" else "child-parent")
            steps.append((u, rel, v, ""))
    return steps

def find_loop_apexes(person_steps, names):
    n = len(person_steps)
    if n == 0:
        return []
    heights = [0]
    for _, rel, _, _ in person_steps:
        delta = 1 if rel.startswith("child-") else (-1 if rel.endswith("-child") else 0)
        heights.append(heights[-1] + delta)
    heights = heights[:-1]

    apex_labels = []
    visited_idx = set()
    for i in range(n):
        if i in visited_idx:
            continue
        prev_h = heights[(i - 1) % n]
        curr_h = heights[i]
        next_h = heights[(i + 1) % n]
        if prev_h < curr_h and next_h < curr_h:
            apex_labels.append(_clean_nm(names.get(person_steps[i][0], person_steps[i][0])))
            visited_idx.add(i)
        elif prev_h < curr_h and next_h == curr_h and person_steps[i][1] == "siblings":
            j = (i + 1) % n
            if heights[(j + 1) % n] < curr_h:
                nm1 = _clean_nm(names.get(person_steps[i][0], person_steps[i][0]))
                nm2 = _clean_nm(names.get(person_steps[j][0], person_steps[j][0]))
                apex_labels.append(f"{nm1} & {nm2} (siblings)")
                visited_idx.update((i, j))

    if not apex_labels and heights:
        max_h = max(heights)
        if max_h > min(heights):
            top_nodes = []
            for i, h in enumerate(heights):
                if h == max_h:
                    nm = _clean_nm(names.get(person_steps[i][0], person_steps[i][0]))
                    if nm not in top_nodes:
                        top_nodes.append(nm)
            if top_nodes:
                apex_labels.append(" & ".join(top_nodes))
    return apex_labels

def summarize_loop_verbiage(closed_loop, adj, names, years, sex, fam_parents):
    steps = extract_person_steps(closed_loop, adj, names, sex, fam_parents)
    if not steps:
        return ""

    start_ix = steps[0][0]
    start_nm = _clean_nm(names.get(start_ix, start_ix))
    apexes = find_loop_apexes(steps, names)

    segments = []
    i = 0
    while i < len(steps):
        u, rel, v, shared = steps[i]
        if rel == "spouses":
            segments.append(("spouse", u, v, 0, 0, ""))
            i += 1
        else:
            seg_start = u
            up, down, shared_note = 0, 0, ""
            while i < len(steps) and steps[i][1] != "spouses":
                _, r_cur, v_cur, sh_cur = steps[i]
                if r_cur.startswith("child-"):
                    if down > 0:
                        break
                    up += 1
                elif r_cur.endswith("-child"):
                    down += 1
                elif r_cur == "siblings":
                    if down > 0:
                        break
                    up += 1
                    down += 1
                    if sh_cur:
                        shared_note = sh_cur
                i += 1
            seg_end = steps[i - 1][2]
            segments.append(("blood", seg_start, seg_end, up, down, shared_note))

    clauses = []
    for idx, (kind, u, v, up, down, sh_note) in enumerate(segments):
        v_nm = _clean_nm(names.get(v, v))
        v_sx = sex.get(v, "U")
        if kind == "spouse":
            if idx == 0:
                clauses.append(f"married [{v_nm}]")
            else:
                clauses.append(f"'s {'husband' if v_sx == 'M' else ('wife' if v_sx == 'F' else 'spouse')} [{v_nm}]")
        else:
            rel_phrase = _blood_relation_label(up, down, v_sx, sh_note)
            if idx == 0:
                clauses.append(f"\x27s {rel_phrase} [{v_nm}]")
            else:
                clauses.append(f"'s {rel_phrase} [{v_nm}]")

    body = "".join(clauses); summary = f"{start_nm} is also {start_nm}{body}." if body.startswith("\x27s") else f"{start_nm} {body}."
    summary = summary.replace(" .", ".").replace(" 's", "'s")
    if apexes:
        apex_tag = " -> ".join(apexes) if len(apexes) > 1 else apexes[0]
        summary = f"[Apex: {apex_tag}] {summary}"
    return summary



