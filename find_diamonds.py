import argparse
import re
from collections import defaultdict


def parse_gedcom(path):
    indis, fams = {}, {}
    xref = kind = None
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        for raw in f:
            parts = raw.rstrip("\r\n").split(" ", 2)
            if not parts[0].isdigit():
                continue
            lvl = int(parts[0])
            if lvl == 0:
                xref, kind = (parts[1], parts[2]) if len(parts) >= 3 and parts[2] in ("INDI", "FAM") else (None, None)
                if kind == "INDI":
                    indis[xref] = {"name": "", "famc": [], "fams": []}
                elif kind == "FAM":
                    fams[xref] = {"husb": None, "wife": None, "chil": []}
            elif kind == "INDI":
                tag, val = parts[1], (parts[2].strip() if len(parts) > 2 else "")
                if lvl == 1 and tag == "NAME" and not indis[xref]["name"]:
                    indis[xref]["name"] = val
                elif lvl == 1 and tag == "FAMC":
                    indis[xref]["famc"].append(val)
                elif lvl == 1 and tag == "FAMS":
                    indis[xref]["fams"].append(val)
            elif kind == "FAM":
                tag, val = parts[1], (parts[2].strip() if len(parts) > 2 else "")
                if lvl == 1 and tag == "HUSB":
                    fams[xref]["husb"] = val
                elif lvl == 1 and tag == "WIFE":
                    fams[xref]["wife"] = val
                elif lvl == 1 and tag == "CHIL":
                    fams[xref]["chil"].append(val)
    return indis, fams


def label_person(indi):
    return re.sub(r"/", "", indi["name"]).strip() if indi and indi["name"] else "?"


def find_diamonds(indis, fams):
    adj = defaultdict(lambda: defaultdict(list))
    for sf_id, sf in fams.items():
        h, w, chils = sf["husb"], sf["wife"], sf["chil"]
        if not (h and w and chils and h in indis and w in indis):
            continue
        for g1 in indis[h]["famc"]:
            for g2 in indis[w]["famc"]:
                if g1 != g2 and g1 in fams and g2 in fams:
                    adj[g1][g2].append((sf_id, h, w))
                    adj[g2][g1].append((sf_id, w, h))

    seen, diamonds = set(), []
    for g1 in sorted(adj):
        for g2 in sorted(adj[g1]):
            if g2 <= g1:
                continue
            for g3 in sorted(adj[g2]):
                if g3 in (g1, g2) or g3 <= g1:
                    continue
                for g4 in sorted(adj[g3]):
                    if g4 in (g1, g2, g3) or g4 <= g1 or g1 not in adj[g4]:
                        continue
                    canon = min((g1, g2, g3, g4), (g1, g4, g3, g2))
                    if canon in seen:
                        continue
                    seen.add(canon)
                    c1, c2, c3, c4 = canon
                    sides = [adj[c1][c2][0], adj[c2][c3][0], adj[c3][c4][0], adj[c4][c1][0]]
                    spouses = {p for _, u, v in sides for p in (u, v)}
                    if len(spouses) == 8:
                        diamonds.append((canon, sides))
    return diamonds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ged", default="merged_geni_master.ged")
    args = ap.parse_args()
    indis, fams = parse_gedcom(args.ged)
    diamonds = find_diamonds(indis, fams)
    print(f"Found {len(diamonds)} 4-corner mutual-cousin diamond(s) in {args.ged}:")
    for idx, (corners, sides) in enumerate(diamonds, 1):
        c_lbls = [f"{label_person(indis.get(fams[g]['husb']))} & {label_person(indis.get(fams[g]['wife']))}" for g in corners]
        print(f"\nDiamond #{idx}: " + " <-> ".join(c_lbls))
        for sf_id, u, v in sides:
            cousins = [label_person(indis.get(c)) for c in fams[sf_id]["chil"]]
            print(f"  - {label_person(indis.get(u))} + {label_person(indis.get(v))} -> children: {', '.join(cousins)}")


if __name__ == "__main__":
    main()
