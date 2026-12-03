import re
from collections import defaultdict, deque

def extract_indi(rec):
    name, sex, birt_yr, deat_yr, mode = "(Unnamed)", "U", None, None, None
    for l in rec["lines"]:
        if l.startswith("1 NAME ") and name == "(Unnamed)":
            name = l[7:].replace("/", "").strip()
        elif l.startswith("1 SEX "):
            sex = l[6:].strip()
        elif l.startswith("1 BIRT"):
            mode = "BIRT"
        elif l.startswith("1 DEAT"):
            mode = "DEAT"
        elif l.startswith("1 "):
            mode = None
        elif l.startswith("2 DATE "):
            ym = re.search(r"\b(\d{4})\b", l[7:])
            yr = int(ym.group(1)) if ym else None
            if mode == "BIRT" and birt_yr is None:
                birt_yr = yr
            elif mode == "DEAT" and deat_yr is None:
                deat_yr = yr

    dates = f"\n({birt_yr or ''}-{deat_yr or ''})" if (birt_yr or deat_yr) else ""
    return {"name": name, "sex": sex, "dates": dates, "birt_yr": birt_yr}

def compute_generations(indis, fams, anchor):
    adj = defaultdict(list)
    for _, husb, wife, chils, _ in fams:
        parents = [p for p in (husb, wife) if p in indis]
        valid_chils = [c for c in chils if c in indis]
        if len(parents) == 2:
            adj[parents[0]].append((parents[1], 0))
            adj[parents[1]].append((parents[0], 0))
        for i in range(len(valid_chils) - 1):
            adj[valid_chils[i]].append((valid_chils[i + 1], 0))
            adj[valid_chils[i + 1]].append((valid_chils[i], 0))
        for p in parents:
            for c in valid_chils:
                adj[p].append((c, +1))
                adj[c].append((p, -1))

    start = anchor if anchor in indis else next(iter(indis))
    gen, q = {start: 0}, deque([start])
    while q:
        curr = q.popleft()
        for nxt, delta in adj[curr]:
            if nxt not in gen:
                gen[nxt] = gen[curr] + delta
                q.append(nxt)

    for ix, data in indis.items():
        if ix not in gen:
            gen[ix] = round((data["birt_yr"] - 1964) / 28.0) if data["birt_yr"] else 0
    return gen

def order_rank_nodes(gen_nodes, fams, indis):
    node_set = set(gen_nodes)
    spouse_of = defaultdict(list)
    has_parents = set()
    sib_groups, node_to_group = [], {}

    for _, husb, wife, chils, _ in fams:
        h = husb.strip("@") if husb in indis else None
        w = wife.strip("@") if wife in indis else None
        if h in node_set and w in node_set:
            if w not in spouse_of[h]:
                spouse_of[h].append(w)
            if h not in spouse_of[w]:
                spouse_of[w].append(h)
        for c in chils:
            if c in indis:
                has_parents.add(c.strip("@"))

    for _, _, _, chils, _ in fams:
        valid_c = [c.strip("@") for c in chils if c in indis and c.strip("@") in node_set]
        if len(valid_c) > 1:
            unmarried = [c for c in valid_c if not spouse_of[c]]
            married = [c for c in valid_c if spouse_of[c]]
            mid = len(married) // 2
            arranged = married[:mid] + unmarried + married[mid:]
            g_idx = len(sib_groups)
            sib_groups.append(arranged)
            for c in arranged:
                node_to_group[c] = g_idx

    ordered, visited = [], set()

    def emit_group(g_idx, anchor_member=None, anchor_side=None):
        grp = list(sib_groups[g_idx])
        if anchor_member in grp:
            if anchor_side == "left" and grp[-1] == anchor_member:
                grp.reverse()
            elif anchor_side == "right" and grp[0] == anchor_member:
                grp.reverse()
        mid = len(grp) / 2.0
        for idx, sib in enumerate(grp):
            if sib not in visited:
                emit_person(sib, "left" if idx < mid else "right")

    def emit_person(person, side):
        if person in visited:
            return
        visited.add(person)
        spouses = [sp for sp in spouse_of[person] if sp not in visited]

        # If a person has 2+ spouses, split them onto both sides: [Spouse1, Person, Spouse2]
        if len(spouses) >= 2:
            half = len(spouses) // 2
            left_sp, right_sp = spouses[:half], spouses[half:]
            for sp in left_sp:
                emit_person(sp, "left")
            ordered.append(person)
            for sp in right_sp:
                emit_person(sp, "right")
            return

        if side == "left":
            for sp in spouses:
                if sp in node_to_group:
                    emit_group(node_to_group[sp], anchor_member=sp, anchor_side="right")
                else:
                    emit_person(sp, "left")
            ordered.append(person)
        else:
            ordered.append(person)
            for sp in spouses:
                if sp in node_to_group:
                    emit_group(node_to_group[sp], anchor_member=sp, anchor_side="left")
                else:
                    emit_person(sp, "right")

    # Prioritize bloodline individuals (who have parents) before parentless in-law spouses
    prioritized = [n for n in gen_nodes if n in has_parents] + [n for n in gen_nodes if n not in has_parents]
    for node in prioritized:
        if node not in visited:
            if node in node_to_group:
                emit_group(node_to_group[node])
            else:
                emit_person(node, "right")
    return ordered
