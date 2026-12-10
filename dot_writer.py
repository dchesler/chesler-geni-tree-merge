import html
from errata_loader import get_custom_nicknames, get_highlight_ids
from tree_layout import spouse_sort_key

EXTRA_FOCUS_IDS = get_highlight_ids()
CUSTOM_NICKNAMES = get_custom_nicknames()

def is_placeholder_name(name):
    low = name.strip().lower()
    return not low or low.startswith(("unknown", "-unknown", "wife of", "husband of", "?"))

def node_colors(node_id, sex):
    if node_id in EXTRA_FOCUS_IDS:
        return "#fff2b2", "#d48806"
    if sex == "F":
        return "#ffe4ec", "#d96b8a"
    if sex == "M":
        return "#dceeff", "#5b9bd5"
    return "#f2f2f2", "#999999"

def sex_edge_color(sex):
    if sex == "F":
        return "#d96b8a"
    if sex == "M":
        return "#5b9bd5"
    return "#777777"

def _display_name(info, xref=None):
    if xref and xref in CUSTOM_NICKNAMES:
        return CUSTOM_NICKNAMES[xref]
    return info["name"]

def format_person_label(info, xref=None):
    yr = f"({info['birt']}-{info['deat']})" if (info["birt"] or info["deat"]) else ""
    lbl = f"{_display_name(info, xref)}\\n{yr}" if yr else info["name"]
    return lbl.replace('"', '\\"')

def html_cell_text(info, xref=None):
    nm = html.escape(_display_name(info, xref))
    yr = f"({info['birt']}-{info['deat']})" if (info["birt"] or info["deat"]) else ""
    if yr:
        return f'<FONT POINT-SIZE="9">{nm}</FONT><BR/><FONT POINT-SIZE="8" COLOR="#444444">{html.escape(yr)}</FONT>'
    return f'<FONT POINT-SIZE="9">{nm}</FONT>'

def write_dot_file(output_path, indis, fams, gen_map, person_ranks, child_to_parent_fam, spouse_fam_count, spouses_of):
    indi_fams_map = {}
    for xref, husb, wife, chils, marr in fams:
        if husb and husb in indis and wife and wife in indis:
            indi_fams_map.setdefault(husb, []).append((xref, wife, chils, marr))
            indi_fams_map.setdefault(wife, []).append((xref, husb, chils, marr))

    multi_cards = {}
    fused_couple_cards = {}
    fused_fam_xrefs = set()
    indi_to_port = {ix.strip("@"): ix.strip("@") for ix in indis}
    spouse_order_chains = []

    for ix, info in indis.items():
        if ix in indi_to_port and indi_to_port[ix.strip("@")] != ix.strip("@"):
            continue
        sp_fams = indi_fams_map.get(ix, [])
        if not sp_fams:
            continue
        sorted_sp_fams = sorted(sp_fams, key=lambda item: spouse_sort_key(item[1], indis, item[3]))

        if len(sorted_sp_fams) == 1:
            fx, sp, chils, marr = sorted_sp_fams[0]
            if (
                fx not in fused_fam_xrefs
                and spouse_fam_count[ix] == 1
                and spouse_fam_count[sp] == 1
                and gen_map.get(ix) == gen_map.get(sp)
                and not is_placeholder_name(info["name"])
                and not is_placeholder_name(indis[sp]["name"])
            ):
                p_id, s_id, f_id = ix.strip("@"), sp.strip("@"), fx.strip("@")
                card_id = f"COUPLE_{f_id}"
                fused_couple_cards[card_id] = (ix, sp, fx, marr)
                fused_fam_xrefs.add(fx)
                indi_to_port[p_id] = f"{card_id}:p1"
                indi_to_port[s_id] = f"{card_id}:p2"
        else:
            unattached_fams = [
                item for item in sorted_sp_fams
                if item[0] not in fused_fam_xrefs
                and spouse_fam_count[item[1]] == 1
                and gen_map.get(item[1]) == gen_map.get(ix)
                and not is_placeholder_name(indis[item[1]]["name"])
            ]
            if 2 <= len(unattached_fams) <= 4:
                card_id = f"MULTI_{ix.strip('@')}"
                multi_cards[card_id] = (ix, unattached_fams)
                indi_to_port[ix.strip("@")] = f"{card_id}:prim"
                for idx, (fx, sp, _, _) in enumerate(unattached_fams):
                    fused_fam_xrefs.add(fx)
                    indi_to_port[sp.strip("@")] = f"{card_id}:sp{idx}"
            elif 2 <= len(sorted_sp_fams) <= 4:
                sp_ids = [sp.strip("@") for _, sp, _, _ in sorted_sp_fams if gen_map.get(sp) == gen_map.get(ix)]
                if len(sp_ids) >= 2:
                    half = len(sp_ids) // 2
                    spouse_order_chains.append(sp_ids[:half] + [ix.strip("@")] + sp_ids[half:])

    for g, nodes in person_ranks.items():
        new_nodes, seen_cards = [], set()
        for nid in nodes:
            port = indi_to_port[nid]
            top_node = port.split(":")[0]
            if top_node not in seen_cards:
                seen_cards.add(top_node)
                new_nodes.append(top_node)
        person_ranks[g] = new_nodes
    with open(output_path, "w", encoding="utf-8") as out:
        out.write("digraph FamilyTree {\n")
        out.write('  graph [label="", rankdir=TB, splines=line, nslimit=2, nslimit1=2, nodesep=0.22, ranksep=0.85, fontname="Segoe UI"];\n')
        out.write('  node [shape=box, style="rounded,filled", fontname="Segoe UI", fontsize=9, margin="0.08,0.04"];\n')
        out.write('  edge [color="#666666", penwidth=1.0, arrowsize=0.6];\n\n')

        for ix, info in indis.items():
            nid = ix.strip("@")
            if indi_to_port[nid] != nid:
                continue
            fill, bord = node_colors(nid, info["sex"])
            out.write(f'  {nid} [label="{format_person_label(info, ix)}", fillcolor="{fill}", color="{bord}"];\n')

        for card_id, (p1, p2, fx, marr) in fused_couple_cards.items():
            id1, id2 = p1.strip("@"), p2.strip("@")
            f1, b1 = node_colors(id1, indis[p1]["sex"])
            f2, b2 = node_colors(id2, indis[p2]["sex"])
            m_lbl = html.escape(f"m.{marr}") if marr else "â™¥"
            out.write(
                f'  {card_id} [shape=plain, label=<<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0" CELLPADDING="5">'
                f'<TR><TD PORT="p1" BGCOLOR="{f1}" COLOR="{b1}">{html_cell_text(indis[p1], p1)}</TD>'
                f'<TD PORT="m" BGCOLOR="#fffbe6" COLOR="#b59a3b"><FONT POINT-SIZE="8">{m_lbl}</FONT></TD>'
                f'<TD PORT="p2" BGCOLOR="{f2}" COLOR="{b2}">{html_cell_text(indis[p2], p2)}</TD></TR></TABLE>>];\n'
            )

        for card_id, (prim, ufams) in multi_cards.items():
            p_id = prim.strip("@")
            p_fill, p_bord = node_colors(p_id, indis[prim]["sex"])
            half = len(ufams) // 2
            cells = []
            for idx in range(half):
                _, sp, _, marr = ufams[idx]
                s_id = sp.strip("@")
                s_fill, s_bord = node_colors(s_id, indis[sp]["sex"])
                m_lbl = html.escape(f"m.{marr}") if marr else "â™¥"
                cells.append(f'<TD PORT="sp{idx}" BGCOLOR="{s_fill}" COLOR="{s_bord}">{html_cell_text(indis[sp], sp)}</TD>')
                cells.append(f'<TD PORT="m{idx}" BGCOLOR="#fffbe6" COLOR="#b59a3b"><FONT POINT-SIZE="8">{m_lbl}</FONT></TD>')
            cells.append(f'<TD PORT="prim" BGCOLOR="{p_fill}" COLOR="{p_bord}">{html_cell_text(indis[prim], prim)}</TD>')
            for idx in range(half, len(ufams)):
                _, sp, _, marr = ufams[idx]
                s_id = sp.strip("@")
                s_fill, s_bord = node_colors(s_id, indis[sp]["sex"])
                m_lbl = html.escape(f"m.{marr}") if marr else "â™¥"
                cells.append(f'<TD PORT="m{idx}" BGCOLOR="#fffbe6" COLOR="#b59a3b"><FONT POINT-SIZE="8">{m_lbl}</FONT></TD>')
                cells.append(f'<TD PORT="sp{idx}" BGCOLOR="{s_fill}" COLOR="{s_bord}">{html_cell_text(indis[sp], sp)}</TD>')
            out.write(f'  {card_id} [shape=plain, label=<<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0" CELLPADDING="5"><TR>{"".join(cells)}</TR></TABLE>>];\n')

        out.write("\n")

        for xref, husb, wife, chils, marr in fams:
            fam_id = xref.strip("@")
            valid_husb = husb if husb in indis else None
            valid_wife = wife if wife in indis else None
            valid_chils = [c for c in chils if c in indis]
            if not valid_husb and not valid_wife and not valid_chils:
                continue

            if f"COUPLE_{fam_id}" in fused_couple_cards:
                for c in valid_chils:
                    out.write(f'  COUPLE_{fam_id}:m -> {indi_to_port[c.strip("@")]} [weight=10];\n')
            elif xref in fused_fam_xrefs:
                prim = valid_husb if f"MULTI_{valid_husb.strip('@')}" in multi_cards else valid_wife
                card_id = f"MULTI_{prim.strip('@')}"
                _, ufams = multi_cards[card_id]
                m_idx = next(i for i, item in enumerate(ufams) if item[0] == xref)
                for c in valid_chils:
                    out.write(f'  {card_id}:m{m_idx} -> {indi_to_port[c.strip("@")]} [weight=10];\n')
            elif valid_husb and not valid_wife:
                if spouse_fam_count[valid_husb] <= 6:
                    for c in valid_chils:
                        out.write(f'  {indi_to_port[valid_husb.strip("@")]} -> {indi_to_port[c.strip("@")]} [weight=10];\n')
            elif valid_wife and not valid_husb:
                if spouse_fam_count[valid_wife] <= 6:
                    for c in valid_chils:
                        out.write(f'  {indi_to_port[valid_wife.strip("@")]} -> {indi_to_port[c.strip("@")]} [weight=10];\n')
            else:
                raw_marr = f"m.{marr}" if marr else "â™¥"
                out.write(f'  {fam_id} [shape=oval, style=filled, label="{raw_marr}", fontsize=8, margin="0.05,0.02", fillcolor="#fffbe6", color="#b59a3b"];\n')

                if valid_husb and spouse_fam_count[valid_husb] <= 6:
                    h_col = sex_edge_color(indis[valid_husb]["sex"])
                    out.write(f'  {indi_to_port[valid_husb.strip("@")]} -> {fam_id} [dir=none, color="{h_col}", penwidth=1.6, weight=30];\n')
                if valid_wife and spouse_fam_count[valid_wife] <= 6:
                    w_col = sex_edge_color(indis[valid_wife]["sex"])
                    out.write(f'  {indi_to_port[valid_wife.strip("@")]} -> {fam_id} [dir=none, color="{w_col}", penwidth=1.6, weight=30];\n')
                for c in valid_chils:
                    out.write(f'  {fam_id} -> {indi_to_port[c.strip("@")]} [weight=10];\n')

        out.write("\n")

        for chain in spouse_order_chains:
            top_chain = []
            for nid in chain:
                top = indi_to_port[nid].split(":")[0]
                if not top_chain or top_chain[-1] != top:
                    top_chain.append(top)
            if len(top_chain) >= 2:
                out.write(f"  {' -> '.join(top_chain)} [style=invis, weight=50];\n")

        out.write("\n")

        for g in sorted(person_ranks.keys()):
            p_nodes = person_ranks.get(g, [])
            if len(p_nodes) > 1:
                out.write(f"  {{ rank=same; {' '.join(p_nodes)} }}\n")

        out.write("}\n")

    return len(fused_couple_cards), len(multi_cards)

