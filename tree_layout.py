import re
from collections import defaultdict, deque

def extract_indi(rec):
    name, sex, birt, deat, mode = "", "U", "", "", None
    for l in rec["lines"]:
        if l.startswith("1 NAME ") and not name:
            name = l[7:].replace("/", "").strip()
        elif l.startswith("1 SEX "):
            sex = l[6:].strip()
        elif l.startswith("1 BIRT"):
            mode = "BIRT"
        elif l.startswith("1 DEAT"):
            mode = "DEAT"
        elif l.startswith("1 "):
            mode = None
        elif l.startswith("2 DATE ") and mode in ("BIRT", "DEAT"):
            ym = re.search(r"\b(\d{4})\b", l[7:])
            yr = ym.group(1) if ym else ""
            if mode == "BIRT" and not birt:
                birt = yr
            elif mode == "DEAT" and not deat:
                deat = yr
    return {"name": name or rec["xref"], "sex": sex, "birt": birt, "deat": deat}

def compute_generations(indis, fams, anchor_xref):
    """
    Assigns generational tiers anchored chronologically by birth year (1960 = Gen 0, 28 yrs/gen)
    and propagates smoothly to undated relatives while keeping children strictly below parents.
    """
    gen_map = {}

    # Seed from known birth years (with death-year fallback ~65 yrs earlier)
    for ix, info in indis.items():
        if info["birt"].isdigit():
            gen_map[ix] = round((int(info["birt"]) - 1960) / 28.0)
        elif info["deat"].isdigit():
            gen_map[ix] = round((int(info["deat"]) - 65 - 1960) / 28.0)

    if anchor_xref in indis and anchor_xref not in gen_map:
        gen_map[anchor_xref] = 0

    # Propagate generations to undated relatives via BFS from dated nodes
    adj = defaultdict(list)
    for _, husb, wife, chils, _ in fams:
        parents = [p for p in (husb, wife) if p in indis]
        children = [c for c in chils if c in indis]
        for p1 in parents:
            for p2 in parents:
                if p1 != p2:
                    adj[p1].append((p2, 0))
            for c in children:
                adj[p1].append((c, 1))
                adj[c].append((p1, -1))

    q = deque(gen_map.keys())
    while q:
        u = q.popleft()
        gu = gen_map[u]
        for v, delta in adj[u]:
            if v not in gen_map:
                gen_map[v] = gu + delta
                q.append(v)

    for ix in indis:
        if ix not in gen_map:
            gen_map[ix] = 0

    # Enforce topological consistency: every child sits at least 1 tier below their parents
    for _ in range(12):
        changed = False
        for _, husb, wife, chils, _ in fams:
            p_gens = [gen_map[p] for p in (husb, wife) if p in gen_map]
            if not p_gens:
                continue
            min_child_gen = max(p_gens) + 1
            for c in chils:
                if c in gen_map and gen_map[c] < min_child_gen:
                    gen_map[c] = min_child_gen
                    changed = True
        if not changed:
            break

    return gen_map

def spouse_sort_key(sp_xref, indis, marr_yr):
    if marr_yr and marr_yr.isdigit():
        return (0, int(marr_yr))
    b = indis.get(sp_xref, {}).get("birt", "")
    if b and b.isdigit():
        return (1, int(b))
    return (2, 9999)

def order_rank_nodes(gen_nodes, fams, indis):
    node_set = set(gen_nodes)
    spouse_of = defaultdict(list)
    children_of = defaultdict(list)
    has_parents = set()

    sorted_fams = sorted(
        fams,
        key=lambda f: min(spouse_sort_key(f[1], indis, f[4]), spouse_sort_key(f[2], indis, f[4]))
    )

    for _, husb, wife, chils, _ in sorted_fams:
        h = husb.strip("@") if husb in indis else None
        w = wife.strip("@") if wife in indis else None
        if h in node_set and w in node_set:
            if w not in spouse_of[h]:
                spouse_of[h].append(w)
            if h not in spouse_of[w]:
                spouse_of[w].append(h)
        valid_c = [c.strip("@") for c in chils if c in indis]
        for c in valid_c:
            has_parents.add(c)
        if h:
            children_of[h].extend(valid_c)
        if w:
            children_of[w].extend(valid_c)

    visited_all = set()
    dfs_rank = {}
    counter = 0

    def dfs(u):
        nonlocal counter
        if u in visited_all:
            return
        visited_all.add(u)
        dfs_rank[u] = counter
        counter += 1
        for sp in spouse_of.get(u, []):
            if sp not in visited_all:
                visited_all.add(sp)
                dfs_rank[sp] = counter
                counter += 1
                for c in children_of.get(sp, []):
                    dfs(c)
        for c in children_of.get(u, []):
            dfs(c)

    all_indis = [ix.strip("@") for ix in indis]
    roots = [n for n in all_indis if n not in has_parents] + all_indis
    for r in roots:
        dfs(r)

    return sorted(gen_nodes, key=lambda n: dfs_rank.get(n, 999999))
