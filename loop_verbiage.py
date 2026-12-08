import re

def _clean(nm):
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
    """Converts (up_steps, down_steps) along a pure bloodline into standard kinship phrasing."""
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
    """Converts bipartite [person, fam, person...] loop into [(u, rel_type, v, shared_parents_str), ...]."""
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
            p_names = " & ".join(_clean(names.get(p, p)) for p in fam_parents.get(fam, ()))
            steps.append((u, "siblings", v, f"children of {p_names}" if p_names else ""))
        elif u_par and not v_par:
            rel = "father-child" if sex.get(u) == "M" else ("mother-child" if sex.get(u) == "F" else "parent-child")
            steps.append((u, rel, v, ""))
        else:
            rel = "child-father" if sex.get(v) == "M" else ("child-mother" if sex.get(v) == "F" else "child-parent")
            steps.append((u, rel, v, ""))
    return steps

def find_loop_apexes(person_steps, names):
    """Finds all oldest local-peak ancestor(s) or sibling-pair apexes around the cycle."""
    n = len(person_steps)
    if n == 0:
        return []
    # Compute relative generation height (up = +1, down = -1, lateral = 0)
    heights = [0]
    for _, rel, _, _ in person_steps:
        delta = 1 if rel.startswith("child-") else (-1 if rel.endswith("-child") else 0)
        heights.append(heights[-1] + delta)
    heights = heights[:-1]  # one height per vertex in cycle

    apex_labels = []
    visited_idx = set()
    for i in range(n):
        if i in visited_idx:
            continue
        prev_h = heights[(i - 1) % n]
        curr_h = heights[i]
        next_h = heights[(i + 1) % n]
        # Peak where path climbed up (prev_h < curr_h) and then descends (next_h < curr_h)
        if prev_h < curr_h and next_h < curr_h:
            apex_labels.append(_clean(names.get(person_steps[i][0], person_steps[i][0])))
            visited_idx.add(i)
        # Sibling-pair apex where path climbs up (prev_h < curr_h), steps laterally across siblings, then descends
        elif prev_h < curr_h and next_h == curr_h and person_steps[i][1] == "siblings":
            j = (i + 1) % n
            if heights[(j + 1) % n] < curr_h:
                nm1 = _clean(names.get(person_steps[i][0], person_steps[i][0]))
                nm2 = _clean(names.get(person_steps[j][0], person_steps[j][0]))
                apex_labels.append(f"{nm1} & {nm2} (siblings)")
                visited_idx.update((i, j))

    # Fallback: global maximum height node(s) if no strict local peak was triggered
    if not apex_labels and heights:
        max_h = max(heights)
        if max_h > min(heights):
            top_nodes = []
            for i, h in enumerate(heights):
                if h == max_h:
                    nm = _clean(names.get(person_steps[i][0], person_steps[i][0]))
                    if nm not in top_nodes:
                        top_nodes.append(nm)
            if top_nodes:
                apex_labels.append(" & ".join(top_nodes))
    return apex_labels

def summarize_loop_verbiage(closed_loop, adj, names, years, sex, fam_parents):
    """Builds a compressed kinship summary with Apex Ancestor(s) and cousin-degree bloodline chunks."""
    steps = extract_person_steps(closed_loop, adj, names, sex, fam_parents)
    if not steps:
        return ""

    start_ix = steps[0][0]
    start_nm = _clean(names.get(start_ix, start_ix))
    apexes = find_loop_apexes(steps, names)

    # Group consecutive bloodline steps between marriage bridges ('spouses')
    segments = []  # list of ("blood", start_node, end_node, up, down, shared_str) or ("spouse", u, v)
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
                    # If we already went down, a new climb starts a second bloodline chunk (multi-apex!)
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
        v_nm = _clean(names.get(v, v))
        v_sx = sex.get(v, "U")
        if kind == "spouse":
            if idx == 0:
                clauses.append(f"married [{v_nm}]")
            else:
                clauses.append(f"'s {'husband' if v_sx == 'M' else ('wife' if v_sx == 'F' else 'spouse')} [{v_nm}]")
        else:
            rel_phrase = _blood_relation_label(up, down, v_sx, sh_note)
            if idx == 0:
                clauses.append(f"is also [{v_nm}]'s {rel_phrase}" if up > down else f"'s {rel_phrase} [{v_nm}]")
                if clauses[-1].startswith("'s "):
                    clauses[-1] = f"has {rel_phrase} [{v_nm}]"
            else:
                clauses.append(f"'s {rel_phrase} [{v_nm}]")

    summary = f"{start_nm} " + "".join(clauses) + "."
    summary = summary.replace(" .", ".").replace(" 's", "'s")
    if apexes:
        apex_tag = " -> ".join(apexes) if len(apexes) > 1 else apexes[0]
        summary = f"[Apex: {apex_tag}] {summary}"
    return summary
