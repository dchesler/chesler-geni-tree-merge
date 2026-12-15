import argparse
import re
from collections import deque
from gedcom_io import parse_gedcom
from bipartite_cycles import build_bipartite_graph, find_simple_paths
from anchor_utils import DEFAULT_MAIN_PERSON

def get_disp(names, xref):
    val = names.get(xref, xref)
    if isinstance(val, (list, tuple)):
        return val[0] if val else xref
    return val or xref

def norm_name(s):
    if isinstance(s, (list, tuple)):
        s = s[0] if s else ""
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(s or ""))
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
        val = names.get(ix)
        if isinstance(val, (list, tuple)):
            all_names.extend(val)
        elif val:
            all_names.append(val)
        norms = [norm_name(n) for n in all_names if n]
        if any(n == qn for n in norms):
            exact.append(ix)
        elif q_toks and any(q_toks.issubset(set(n.split())) for n in norms):
            subset.append(ix)
    matches = exact if exact else subset
    if not matches:
        raise SystemExit(f"No person matching '{query}' found.")
    return sorted(set(matches))

def parse_fams(records):
    fams = {}
    for r in records:
        if r["tag"] == "FAM" and r["xref"]:
            husb = next((l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 HUSB @")), None)
            wife = next((l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 WIFE @")), None)
            chils = {l.split(" ", 2)[2].strip() for l in r["lines"] if l.startswith("1 CHIL @")}
            fams[r["xref"]] = {"husb": husb, "wife": wife, "chil": chils}
    return fams

def find_marriage_fams(sp1_xrefs, sp2_xrefs, fams):
    s1, s2 = set(sp1_xrefs), set(sp2_xrefs)
    return {
        fx for fx, f in fams.items()
        if (f["husb"] in s1 and f["wife"] in s2) or (f["husb"] in s2 and f["wife"] in s1)
    }

def step_relation(u, fam_xref, v, fams):
    f = fams.get(fam_xref, {})
    h, w, ch = f.get("husb"), f.get("wife"), f.get("chil", set())
    u_role = "husb" if u == h else ("wife" if u == w else ("chil" if u in ch else ""))
    v_role = "husb" if v == h else ("wife" if v == w else ("chil" if v in ch else ""))
    if {u_role, v_role} == {"husb", "wife"}:
        return "spouses"
    if u_role == "chil" and v_role == "chil":
        return "siblings"
    if u_role == "chil" and v_role == "husb":
        return "child-father"
    if u_role == "chil" and v_role == "wife":
        return "child-mother"
    if u_role == "husb" and v_role == "chil":
        return "father-child"
    if u_role == "wife" and v_role == "chil":
        return "mother-child"
    return "related"

def format_bipartite_path(xrefs, fams, names):
    parts = [f"{get_disp(names, xrefs[0])} [{xrefs[0]}]"]
    for i in range(0, len(xrefs) - 2, 2):
        u, fam, v = xrefs[i], xrefs[i + 1], xrefs[i + 2]
        rel = step_relation(u, fam, v, fams)
        parts.append(f"--[{rel}]--> {get_disp(names, v)} [{v}]")
    return " ".join(parts)

def shortest_connection(adj, start, goal):
    if start == goal:
        return [start]
    q = deque([(start, [start])])
    seen = {start}
    while q:
        cur, path = q.popleft()
        for item in adj.get(cur, ()):
            nxt = item[0] if isinstance(item, tuple) else item
            if nxt in seen:
                continue
            new_path = path + [nxt]
            if nxt == goal:
                return new_path
            seen.add(nxt)
            q.append((nxt, new_path))
    return None

def deduplicate_and_factor(raw_paths):
    fam_seen = set()
    unique_xref_paths = []
    for p in raw_paths:
        xrefs = [(n[0] if isinstance(n, tuple) else n) for n in p]
        fam_sig = tuple(x for x in xrefs if x.startswith("@F"))
        if fam_sig not in fam_seen:
            fam_seen.add(fam_sig)
            unique_xref_paths.append(xrefs)

    if len(unique_xref_paths) <= 1:
        return [], [], unique_xref_paths

    # Common prefix (ending on an @I...@ node)
    pref = list(unique_xref_paths[0])
    for xp in unique_xref_paths[1:]:
        i = 0
        while i < len(pref) and i < len(xp) and pref[i] == xp[i]:
            i += 1
        pref = pref[:i]
    if pref and pref[-1].startswith("@F"):
        pref = pref[:-1]

    # Common suffix (starting on an @I...@ node)
    suff = list(unique_xref_paths[0])
    for xp in unique_xref_paths[1:]:
        i = 1
        while i <= len(suff) and i <= len(xp) and suff[-i] == xp[-i]:
            i += 1
        suff = suff[len(suff) - i + 1:] if i > 1 else []
    if suff and suff[0].startswith("@F"):
        suff = suff[1:]

    return pref, suff, unique_xref_paths

def main():
    ap = argparse.ArgumentParser(description="Find deduplicated simple kinship paths between two people, with optional main-person context and marriage exclusions.")
    ap.add_argument("--ged", default="merged_geni_master.ged", help="Input GEDCOM file")
    ap.add_argument("--person1", required=True, help="First person (name or @I...@ XREF)")
    ap.add_argument("--person2", required=True, help="Second person (name or @I...@ XREF)")
    ap.add_argument("--main-person", default=DEFAULT_MAIN_PERSON, help="Optional focal person to show shortest connections to Person 1 and Person 2 (pass '' to skip)")
    ap.add_argument("--exclude-marriage", action="append", default=[], help="Exclude marriage between two spouses, formatted 'Spouse A, Spouse B' (repeatable)")
    ap.add_argument("--max-hops", type=int, default=16, help="Maximum person-to-person hops to search (default: 16)")
    ap.add_argument("--limit", type=int, default=15, help="Maximum number of distinct routes to print (default: 15)")
    args = ap.parse_args()

    records = parse_gedcom(args.ged)
    names, adj = build_bipartite_graph(records)
    fams = parse_fams(records)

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
        mfams = find_marriage_fams(xa, xb, fams)
        if not mfams:
            print(f"Warning: No marriage FAM found between '{s_a}' and '{s_b}'.")
        else:
            print(f"Excluding marriage FAM(s) between {s_a} and {s_b}: {', '.join(sorted(mfams))}")
            blocked_fams |= mfams

    if args.main_person and args.main_person.strip():
        mp_list = resolve_person(args.main_person, records, names)
        mp = mp_list[0]
        print(f"\n=== Focal Context ({get_disp(names, mp)} [{mp}]) ===")
        for label, target in [("Person 1", p1), ("Person 2", p2)]:
            sp = shortest_connection(adj, mp, target)
            if sp:
                hops = (len(sp) - 1) // 2
                print(f"  To {label} ({get_disp(names, target)}, {hops} hop{'s' if hops != 1 else ''}): {format_bipartite_path(sp, fams, names)}")
            else:
                print(f"  To {label} ({get_disp(names, target)}): No connection found.")

    filtered_adj = {
        k: [e for e in edges if (e[0] if isinstance(e, tuple) else e) not in blocked_fams]
        for k, edges in adj.items()
        if k not in blocked_fams
    }
    raw_paths = find_simple_paths(filtered_adj, p1, p2, max_edges=args.max_hops * 2)
    pref, suff, unique_paths = deduplicate_and_factor(raw_paths)

    print(f"\n=== Distinct Routes Between {get_disp(names, p1)} [{p1}] and {get_disp(names, p2)} [{p2}] ({len(unique_paths)} unique route(s) from {len(raw_paths)} raw paths) ===")
    if len(pref) >= 3:
        print(f"\nShared Prefix Stem ({(len(pref)-1)//2} hops):")
        print("  " + format_bipartite_path(pref, fams, names))
    if len(suff) >= 3:
        print(f"\nShared Suffix Stem ({(len(suff)-1)//2} hops):")
        print("  " + format_bipartite_path(suff, fams, names))

    for idx, xp in enumerate(unique_paths[:args.limit], 1):
        total_hops = (len(xp) - 1) // 2
        start_i = max(0, len(pref) - 1) if len(pref) >= 3 else 0
        end_i = (len(xp) - len(suff) + 1) if len(suff) >= 3 else len(xp)
        mid = xp[start_i:end_i] if end_i > start_i else xp
        label = "Bridge Segment" if (len(pref) >= 3 or len(suff) >= 3) else "Full Path"
        print(f"\nRoute #{idx} ({total_hops} total hop{'s' if total_hops != 1 else ''}) — {label}:")
        print("  " + format_bipartite_path(mid, fams, names))

    if len(unique_paths) > args.limit:
        print(f"\n... truncated ({len(unique_paths) - args.limit} more route(s); increase --limit to view all).")

if __name__ == "__main__":
    main()