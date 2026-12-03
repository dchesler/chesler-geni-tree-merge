import html

ANCHOR_XREF = "@I5630264564250081239@"
HIGHLIGHT_IDS = {"I5630264564250081239", "I5630272463700021249"}

def escape_label(text):
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")

def html_cell_text(data):
    name = html.escape(data["name"])
    dates = html.escape(data["dates"].lstrip("\n")) if data["dates"] else ""
    return f"{name}<BR/>{dates}" if dates else name

def node_colors(node_id, sex):
    if node_id.startswith("I_PLACEHOLDER_"):
        return "#f5f5f5", "#888888"
    if node_id in HIGHLIGHT_IDS:
        return "#fff2b2", "#d48806"
    if sex == "M":
        return "#dceeff", "#5b9bd5"
    if sex == "F":
        return "#ffe4ec", "#d96b8a"
    return "#f2f2f2", "#999999"

def sex_edge_color(sex):
    return "#4a7ebb" if sex == "M" else ("#c95b7b" if sex == "F" else "#777777")

def write_dot_file(output_path, indis, fams, gen_map, person_ranks, child_to_parent_fam, spouse_fam_count, spouses_of):
    fused_fams = set()
    indi_to_node, indi_to_port = {}, {}
    fam_to_port = {}
    multi_cards = []
    claimed_indis = set()

    # 1. Fuse multi-marriage people + their unattached spouses into [Spouse1 | m1 | Center | m2 | Spouse2] cards
    fams_by_spouse = {ix: [] for ix in indis}
    for xref, husb, wife, chils, marr in fams:
        if husb in indis and wife in indis:
            fams_by_spouse[husb].append((xref, wife, chils, marr))
            fams_by_spouse[wife].append((xref, husb, chils, marr))

    for ix, cnt in spouse_fam_count.items():
        if cnt >= 2 and ix in indis and ix not in claimed_indis:
            unattached_fams = [
                (fx, sp, chils, marr) for fx, sp, chils, marr in fams_by_spouse[ix]
                if sp not in claimed_indis and spouse_fam_count[sp] == 1
                and sp not in child_to_parent_fam and gen_map.get(sp) == gen_map.get(ix)
            ]
            if len(unattached_fams) >= 2:
                card_id = f"MULTI_{ix.strip('@')}"
                claimed_indis.add(ix)
                indi_to_node[ix.strip("@")] = card_id
                indi_to_port[ix.strip("@")] = f"{card_id}:center"
                for idx, (fx, sp, _, _) in enumerate(unattached_fams):
                    claimed_indis.add(sp)
                    fused_fams.add(fx.strip("@"))
                    indi_to_node[sp.strip("@")] = card_id
                    indi_to_port[sp.strip("@")] = f"{card_id}:sp{idx}"
                    fam_to_port[fx.strip("@")] = f"{card_id}:m{idx}"
                multi_cards.append((card_id, ix, unattached_fams))

    # 2. Fuse remaining monogamous couples into [LeftSpouse | mid | RightSpouse] cards
    for xref, husb, wife, _, _ in fams:
        fam_id = xref.strip("@")
        if fam_id in fused_fams or husb in claimed_indis or wife in claimed_indis:
            continue
        if husb in indis and wife in indis and spouse_fam_count[husb] == 1 and spouse_fam_count[wife] == 1:
            if gen_map.get(husb) == gen_map.get(wife):
                fused_fams.add(fam_id)
                claimed_indis.update((husb, wife))
                c_node = f"COUPLE_{fam_id}"
                left_sp, right_sp = (wife, husb) if (wife in child_to_parent_fam and husb not in child_to_parent_fam) else (husb, wife)
                l_id, r_id = left_sp.strip("@"), right_sp.strip("@")
                indi_to_node[l_id], indi_to_node[r_id] = c_node, c_node
                indi_to_port[l_id], indi_to_port[r_id] = f"{c_node}:p1", f"{c_node}:p2"

    for xref in indis:
        nid = xref.strip("@")
        indi_to_node.setdefault(nid, nid)
        indi_to_port.setdefault(nid, nid)

    fam_ranks = {g: [] for g in person_ranks}

    with open(output_path, "w", encoding="utf-8") as out:
        out.write("digraph FamilyTree {\n")
        out.write('  graph [label="", rankdir=TB, splines=polyline, nodesep=0.25, ranksep=0.55, fontname="Segoe UI"];\n')
        out.write('  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=10, margin="0.10,0.05"];\n')
        out.write('  edge [color="#777777", arrowsize=0.55];\n\n')

        for xref, data in indis.items():
            nid = xref.strip("@")
            if indi_to_node[nid] != nid:
                continue
            fill, border = node_colors(nid, data["sex"])
            style_extra = ', style="rounded,filled,dashed"' if nid.startswith("I_PLACEHOLDER_") else ""
            label = escape_label(f"{data['name']}{data['dates']}")
            out.write(f'  {nid} [label="{label}", fillcolor="{fill}", color="{border}"{style_extra}];\n')

        out.write("\n")

        # Emit multi-marriage fused cards
        for card_id, center_ix, ufams in multi_cards:
            c_id = center_ix.strip("@")
            c_fill, c_bord = node_colors(c_id, indis[center_ix]["sex"])
            half = len(ufams) // 2
            cells = []
            for idx in range(half):
                _, sp, _, marr = ufams[idx]
                s_id = sp.strip("@")
                s_fill, s_bord = node_colors(s_id, indis[sp]["sex"])
                m_lbl = html.escape(f"m.{marr}") if marr else "&#9829;"
                cells.append(f'<TD PORT="sp{idx}" BGCOLOR="{s_fill}" COLOR="{s_bord}">{html_cell_text(indis[sp])}</TD>')
                cells.append(f'<TD PORT="m{idx}" BGCOLOR="#fffbe6" COLOR="#b59a3b"><FONT POINT-SIZE="8">{m_lbl}</FONT></TD>')
            cells.append(f'<TD PORT="center" BGCOLOR="{c_fill}" COLOR="{c_bord}">{html_cell_text(indis[center_ix])}</TD>')
            for idx in range(half, len(ufams)):
                _, sp, _, marr = ufams[idx]
                s_id = sp.strip("@")
                s_fill, s_bord = node_colors(s_id, indis[sp]["sex"])
                m_lbl = html.escape(f"m.{marr}") if marr else "&#9829;"
                cells.append(f'<TD PORT="m{idx}" BGCOLOR="#fffbe6" COLOR="#b59a3b"><FONT POINT-SIZE="8">{m_lbl}</FONT></TD>')
                cells.append(f'<TD PORT="sp{idx}" BGCOLOR="{s_fill}" COLOR="{s_bord}">{html_cell_text(indis[sp])}</TD>')
            out.write(f'  {card_id} [shape=plain, label=<<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0" CELLPADDING="5"><TR>{"".join(cells)}</TR></TABLE>>];\n')

        out.write("\n")

        for xref, husb, wife, chils, marr in fams:
            fam_id = xref.strip("@")
            valid_husb = husb if husb in indis else None
            valid_wife = wife if wife in indis else None
            valid_chils = [c for c in chils if c in indis]
            if not valid_husb and not valid_wife and not valid_chils:
                continue

            if fam_id in fam_to_port:
                for c in valid_chils:
                    out.write(f'  {fam_to_port[fam_id]} -> {indi_to_port[c.strip("@")]} [weight=10];\n')
            elif fam_id in fused_fams:
                c_node = f"COUPLE_{fam_id}"
                left_sp, right_sp = (valid_wife, valid_husb) if (valid_wife in child_to_parent_fam and valid_husb not in child_to_parent_fam) else (valid_husb, valid_wife)
                l_id, r_id = left_sp.strip("@"), right_sp.strip("@")
                l_fill, l_bord = node_colors(l_id, indis[left_sp]["sex"])
                r_fill, r_bord = node_colors(r_id, indis[right_sp]["sex"])
                marr_label = html.escape(f"m.{marr}") if marr else "&#9829;"
                out.write(
                    f'  {c_node} [shape=plain, label=<<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0" CELLPADDING="5">'
                    f'<TR><TD PORT="p1" BGCOLOR="{l_fill}" COLOR="{l_bord}">{html_cell_text(indis[left_sp])}</TD>'
                    f'<TD PORT="mid" BGCOLOR="#fffbe6" COLOR="#b59a3b"><FONT POINT-SIZE="8">{marr_label}</FONT></TD>'
                    f'<TD PORT="p2" BGCOLOR="{r_fill}" COLOR="{r_bord}">{html_cell_text(indis[right_sp])}</TD></TR></TABLE>>];\n'
                )
                for c in valid_chils:
                    out.write(f'  {c_node}:mid -> {indi_to_port[c.strip("@")]} [weight=10];\n')
            else:
                fam_gen = gen_map[valid_husb] if valid_husb else (gen_map[valid_wife] if valid_wife else gen_map[valid_chils[0]] - 1)
                fam_ranks.setdefault(fam_gen, []).append(fam_id)
                raw_marr = f"m.{marr}" if marr else "♥"
                out.write(f'  {fam_id} [shape=oval, style=filled, label="{raw_marr}", fontsize=8, margin="0.05,0.02", fillcolor="#fffbe6", color="#b59a3b"];\n')

                if valid_husb:
                    h_col = sex_edge_color(indis[valid_husb]["sex"])
                    out.write(f'  {indi_to_port[valid_husb.strip("@")]} -> {fam_id} [dir=none, color="{h_col}", penwidth=1.6, weight=30];\n')
                if valid_wife:
                    w_col = sex_edge_color(indis[valid_wife]["sex"])
                    out.write(f'  {indi_to_port[valid_wife.strip("@")]} -> {fam_id} [dir=none, color="{w_col}", penwidth=1.6, weight=30];\n')
                for c in valid_chils:
                    out.write(f'  {fam_id} -> {indi_to_port[c.strip("@")]} [weight=10];\n')

        out.write("\n")

        for g in sorted(set(person_ranks.keys()) | set(fam_ranks.keys())):
            seen_in_rank, rank_nodes = set(), []
            for nid in person_ranks.get(g, []):
                mapped = indi_to_node[nid]
                if mapped not in seen_in_rank:
                    seen_in_rank.add(mapped)
                    rank_nodes.append(mapped)
            if rank_nodes:
                out.write(f"  {{ rank=same; {' '.join(rank_nodes)} }}\n")
            if fam_ranks.get(g):
                out.write(f"  {{ rank=same; {' '.join(fam_ranks[g])} }}\n")

        out.write("}\n")

    return len(fused_fams), len(multi_cards)

