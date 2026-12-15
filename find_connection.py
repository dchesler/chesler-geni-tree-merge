import argparse
import re
from collections import deque
from gedcom_io import parse_gedcom
from bipartite_cycles import build_bipartite_graph, find_simple_paths
from anchor_utils import DEFAULT_MAIN_PERSON

def norm_name(s):
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", s or "")
    s = s.replace("/", " ").lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())

def resolve_person(query, records, names):
    q = query.strip()
    if q.startswith("@I") and q.endswith("@"):
        if q in names:
            return [q]
        raise SystemExit(f"XREF '{q}' not found in GEDCOM.")
    qn = norm_name(q)
    q_toks = set(qn.split())
    exact, subset = [], []
    for r in records:
        if r["tag"] != "INDI" or not r["xref"]:
            continue
        ix = r["xref"]
        all_names = [l[7:].strip() for l in r["lines"] if l.startswith("1 NAME ")]
        if not all_names:
            all_names = [names.get(ix, "")]
        norms = [norm_name(n) for n in all_names]
        if any(n == qn for n in norms):
            exact.append(ix)
        elif q_toks and any(q_toks.issubset(set(n.split())) for n in norms):
            subset.append(ix)
    matches = exact if exact else subset
    if not matches:
        raise SystemExit(f"No person matching '{query}' found.")
    return sorted(set(matches))

def find_marriage_fams(sp1_xrefs, sp2_xrefs, records):
    s1, s2 = set(sp1_xrefs), set(sp2_xrefs)
    blocked = set()
    for r in records:
        if r["tag"] != "FAM" or not r["xref"]:
            continue
        husb = next((l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 HUSB @")), None)
        wife = next((l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 WIFE @")), None)
        if (husb in s1 and wife in s2) or (husb in s2 and wife in s1):
            blocked.add(r["xref"])
    return blocked

def format_bipartite_path(path, adj, names):
    parts = [f"{names.get(path[0], path[0])} [{path[0]}]"]
    for i in range(0, len(path) - 2, 2):
        u, fam, v = path[i], path[i + 1], path[i + 2]
        r_u = next((lbl for nxt, lbl in adj[u] if nxt == fam), "")
        r_v = next((lbl for nxt, lbl in adj[fam] if nxt == v), "")
        if r_u in ("husband in", "wife in") and r_v in ("has husband", "has wife"):
            rel = "spouses"
        elif r_u == "child in" and r_v == "has child":
            rel = "siblings"
        elif r_u == "child in" and r_v == "has husband":
            rel = "child-father"
        elif r_u == "child in" and r_v == "has wife":
            rel = "child-mother"
        elif r_u == "husband in" and r_v == "has child":
            rel = "father-child"
        elif r_u == "wife in" and r_v == "has child":
            rel = "mother-child"
        else:
            rel = f"{r_u}/{r_v}"
        parts.append(f"--[{rel}]--> {names.get(v, v)} [{v}]")
    return " ".join(parts)

def shortest_connection(adj, start, goal):
    if start == goal:
        return [start]
    q = deque([(start, [start])])
    seen = {start}
    while q:
        cur, path = q.popleft()
        for nxt, _ in adj.get(cur, ()):
            if nxt in seen:
                continue
            new_path = path + [nxt]
            if nxt == goal:
                return new_path
            seen.add(nxt)
            q.append((nxt, new_path))
    return None

def main():
    ap = argparse.ArgumentParser(description="Find all simple kinship paths between two people, with optional main-person context and marriage exclusions.")
    ap.add_argument("--ged", default="merged_geni_master.ged", help="Input GEDCOM file")
    ap.add_argument("--person1", required=True, help="First person (name or @I...@ XREF)")
    ap.add_argument("--person2", required=True, help="Second person (name or @I...@ XREF)")
    ap.add_argument("--main-person", default=DEFAULT_MAIN_PERSON, help="Optional focal person to show shortest connections to Person 1 and Person 2 (pass '' to skip)")
    ap.add_argument("--exclude-marriage", action="append", default=[], help="Exclude marriage between two spouses, formatted 'Spouse A, Spouse B' (repeatable)")
    ap.add_argument("--max-hops", type=int, default=16, help="Maximum person-to-person hops to search (default: 16)")
    ap.add_argument("--limit", type=int, default=25, help="Maximum number of paths to print (default: 25)")
    args = ap.parse_args()

    records = parse_gedcom(args.ged)
    adj, names = build_bipartite_graph(records)

    p1_list = resolve_person(args.person1, records, names)
    p2_list = resolve_person(args.person2, records, names)
    if len(p1_list) > 1:
        print(f"Note: '{args.person1}' matched {len(p1_list)} profiles ({', '.join(p1_list)}); using {p1_list[0]}.")
    if len(p2_list) > 1:
        print(f"Note: '{args.person2}' matched {len(p2_list)} profiles ({', '.join(p2_list)}); using {p2_list[0]}.")
    p1, p2 = p1_list[0], p2_list[0]

    blocked_fams = set()
    for pair_str in args.exclude_marriage:
        if "," not in pair_str:
            raise SystemExit(f"--exclude-marriage must be 'Spouse A, Spouse B', got: '{pair_str}'")
        s_a, s_b = [x.strip() for x in pair_str.split(",", 1)]
        xa = resolve_person(s_a, records, names)
        xb = resolve_person(s_b, records, names)
        fams = find_marriage_fams(xa, xb, records)
        if not fams:
            print(f"Warning: No marriage FAM found between '{s_a}' and '{s_b}'.")
        else:
            print(f"Excluding marriage FAM(s) between {s_a} and {s_b}: {', '.join(sorted(fams))}")
            blocked_fams |= fams

    if args.main_person and args.main_person.strip():
        mp_list = resolve_person(args.main_person, records, names)
        mp = mp_list[0]
        print(f"\n=== Focal Context ({names[mp]} [{mp}]) ===")
        for label, target in [("Person 1", p1), ("Person 2", p2)]:
            sp = shortest_connection(adj, mp, target)
            if sp:
                hops = (len(sp) - 1) // 2
                print(f"  To {label} ({names[target]}, {hops} hop{'s' if hops != 1 else ''}): {format_bipartite_path(sp, adj, names)}")
            else:
                print(f"  To {label} ({names[target]}): No connection found.")

    filtered_adj = {
        k: [(nxt, lbl) for nxt, lbl in edges if nxt not in blocked_fams]
        for k, edges in adj.items()
        if k not in blocked_fams
    }
    paths = find_simple_paths(filtered_adj, p1, p2, max_edges=args.max_hops * 2)
    print(f"\n=== Paths Between {names[p1]} [{p1}] and {names[p2]} [{p2}] (Found {len(paths)}) ===")
    for idx, p in enumerate(paths[:args.limit], 1):
        hops = (len(p) - 1) // 2
        print(f"\nPath #{idx} ({hops} hop{'s' if hops != 1 else ''}):")
        print("  " + format_bipartite_path(p, adj, names))
    if len(paths) > args.limit:
        print(f"\n... truncated ({len(paths) - args.limit} more path(s); increase --limit to view all).")

if __name__ == "__main__":
    main()