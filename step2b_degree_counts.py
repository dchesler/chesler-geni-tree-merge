import argparse
import re
from anchor_utils import DEFAULT_MAIN_PERSON
from collections import defaultdict, deque

def parse_ged(path):
    txt = open(path, encoding="utf-8-sig", errors="replace").read().replace("\r\n", "\n")
    indis, fams = {}, {}
    for blk in re.split(r"(?=\n0 @)", "\n" + txt):
        b = blk.strip()
        if not b.startswith("0 @"):
            continue
        parts = b.splitlines()[0].split(" ")
        xref, kind = parts[1], parts[2] if len(parts) > 2 else ""
        if kind == "INDI":
            nm = next((l[7:].replace("/", "").strip() for l in b.splitlines() if l.startswith("1 NAME ")), xref)
            indis[xref] = nm
        elif kind == "FAM":
            husb = next((l.split(" ")[2].strip() for l in b.splitlines() if l.startswith("1 HUSB @")), None)
            wife = next((l.split(" ")[2].strip() for l in b.splitlines() if l.startswith("1 WIFE @")), None)
            chils = [l.split(" ")[2].strip() for l in b.splitlines() if l.startswith("1 CHIL @")]
            fams[xref] = (husb, wife, chils)
    return indis, fams

def bfs_counts(start, adj):
    dist = {start: 0}
    q = deque([start])
    while q:
        u = q.popleft()
        for v in adj[u]:
            if v not in dist:
                dist[v] = dist[u] + 1
                q.append(v)
    by_deg = defaultdict(list)
    for node, d in dist.items():
        by_deg[d].append(node)
    return by_deg, len(dist)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ged", default="merged_geni_master.ged")
    ap.add_argument("--main-person", default=DEFAULT_MAIN_PERSON)
    ap.add_argument("--out", default="degrees_of_separation.txt")
    args = ap.parse_args()

    indis, fams = parse_ged(args.ged)
    target = args.main_person.lower()
    matches = [ix for ix, nm in indis.items() if target in nm.lower()]
    if not matches:
        raise SystemExit(f"Main person '{args.main_person}' not found in {args.ged}")
    root = matches[0]

    adj_civil = defaultdict(set)      # Parent <-> Child = 1 (Siblings = 2 via parents; blood only)
    adj_social_s2 = defaultdict(set)  # Parent <-> Child = 1, Spouse <-> Spouse = 1 (Siblings = 2)
    adj_social_s1 = defaultdict(set)  # Parent <-> Child = 1, Spouse <-> Spouse = 1, Sibling <-> Sibling = 1

    for husb, wife, chils in fams.values():
        pars = [p for p in (husb, wife) if p in indis]
        valid_chils = [c for c in chils if c in indis]

        for p in pars:
            for c in valid_chils:
                for g in (adj_civil, adj_social_s2, adj_social_s1):
                    g[p].add(c)
                    g[c].add(p)

        if len(pars) == 2:
            p1, p2 = pars
            for g in (adj_social_s2, adj_social_s1):
                g[p1].add(p2)
                g[p2].add(p1)

        for i in range(len(valid_chils)):
            for j in range(i + 1, len(valid_chils)):
                c1, c2 = valid_chils[i], valid_chils[j]
                adj_social_s1[c1].add(c2)
                adj_social_s1[c2].add(c1)

    modes = [
        ("1. CIVIL / CONSANGUINITY DEGREES (Blood Only: Parent/Child = 1, Sibling = 2, No Spouses)", adj_civil),
        ("2. ALL RELATIVES & IN-LAWS (Parent/Child = 1, Spouse = 1, Sibling = 2 via Parents)", adj_social_s2),
        ("3. SHORTEST GRAPH HOPS (Parent/Child = 1, Sibling = 1, Spouse = 1)", adj_social_s1),
    ]

    out = [
        f"=== DEGREES OF SEPARATION FROM: {indis[root]} [{root}] ===",
        f"Total individuals in {args.ged}: {len(indis)}\n"
    ]

    for title, adj in modes:
        by_deg, total_reached = bfs_counts(root, adj)
        out.append("=" * 78)
        out.append(title)
        out.append(f"Reachable people: {total_reached} / {len(indis)} (Unreachable/disconnected: {len(indis) - total_reached})\n")
        out.append(f"{'Degree':<8} {'Count':<10} {'Cumulative':<12} {'Sample People'}")
        out.append("-" * 78)
        cum = 0
        for d in sorted(by_deg):
            people = by_deg[d]
            cum += len(people)
            samples = ", ".join(indis[x] for x in sorted(people)[:4])
            if len(people) > 4:
                samples += f" ... (+{len(people) - 4} more)"
            out.append(f"{d:<8} {len(people):<10} {cum:<12} {samples}")
        out.append("")

    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    print("\n".join(out))

if __name__ == "__main__":
    main()

