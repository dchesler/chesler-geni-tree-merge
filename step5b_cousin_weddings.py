import argparse
import re

def parse_ged(path):
    txt = open(path, encoding="utf-8-sig", errors="replace").read().replace("\r\n", "\n")
    indis, fams, subms, notes = {}, {}, {}, {}

    for blk in re.split(r"(?=\n0 @)", "\n" + txt):
        b = blk.strip()
        if not b.startswith("0 @"):
            continue
        lines = b.splitlines()
        parts = lines[0].split(" ")
        xref, kind = parts[1], parts[2] if len(parts) > 2 else ""

        if kind == "SUBM":
            subms[xref] = next((l[7:].strip() for l in lines if l.startswith("1 NAME ")), xref)
        elif kind == "NOTE":
            notes[xref] = " ".join(l.split(" ", 2)[2].strip() for l in lines if len(l.split(" ", 2)) > 2)
        elif kind == "INDI":
            rec = {"names": [], "birt": ["", ""], "deat": ["", ""], "buri": ["", ""],
                   "resi": [], "subm": "", "chan": "", "notes": [], "fams": [], "famc": [], "gid": ""}
            cur = None
            for l in lines[1:]:
                p = l.split(" ", 2)
                lvl, tag, val = int(p[0]), p[1], (p[2].strip() if len(p) > 2 else "")
                if lvl == 1:
                    cur = tag
                    if tag == "NAME": rec["names"].append(val.replace("/", "").strip())
                    elif tag == "SUBM": rec["subm"] = val
                    elif tag == "NOTE": rec["notes"].append(val)
                    elif tag == "FAMS": rec["fams"].append(val)
                    elif tag == "FAMC": rec["famc"].append(val)
                    elif tag == "RFN" and val.startswith("geni:"): rec["gid"] = val.split(":", 1)[1]
                elif lvl == 2:
                    if cur == "BIRT" and tag in ("DATE", "PLAC"): rec["birt"][0 if tag == "DATE" else 1] = val
                    elif cur == "DEAT" and tag in ("DATE", "PLAC"): rec["deat"][0 if tag == "DATE" else 1] = val
                    elif cur == "BURI" and tag in ("DATE", "PLAC"): rec["buri"][0 if tag == "DATE" else 1] = val
                    elif cur == "RESI" and tag == "PLAC": rec["resi"].append(val)
                    elif cur == "CHAN" and tag == "DATE": rec["chan"] = val
            if not rec["gid"] and re.match(r"^@I\d+@$", xref):
                rec["gid"] = xref[2:-1]
            indis[xref] = rec
        elif kind == "FAM":
            rec = {"husb": None, "wife": None, "chil": [], "marr": ["", ""], "subm": "", "chan": "", "notes": []}
            cur = None
            for l in lines[1:]:
                p = l.split(" ", 2)
                lvl, tag, val = int(p[0]), p[1], (p[2].strip() if len(p) > 2 else "")
                if lvl == 1:
                    cur = tag
                    if tag == "HUSB": rec["husb"] = val
                    elif tag == "WIFE": rec["wife"] = val
                    elif tag == "CHIL": rec["chil"].append(val)
                    elif tag == "SUBM": rec["subm"] = val
                    elif tag == "NOTE": rec["notes"].append(val)
                elif lvl == 2:
                    if cur == "MARR" and tag in ("DATE", "PLAC"): rec["marr"][0 if tag == "DATE" else 1] = val
                    elif cur == "CHAN" and tag == "DATE": rec["chan"] = val
            fams[xref] = rec
    return indis, fams, subms, notes

def parents_of(ix, indis, fams):
    pars = set()
    for fx in indis.get(ix, {}).get("famc", []):
        f = fams.get(fx)
        if f:
            if f["husb"]: pars.add(f["husb"])
            if f["wife"]: pars.add(f["wife"])
    return pars

def grandparents_of(ix, indis, fams):
    gps = set()
    for par in parents_of(ix, indis, fams):
        gps.update(parents_of(par, indis, fams))
    return gps

def fmt_ev(ev):
    d, pl = ev
    return f"{d} @ {pl}" if (d and pl) else (d or pl or "Unknown")

def display_name(ix, indis):
    if not ix or ix not in indis:
        return ix or "?"
    return " / ".join(dict.fromkeys(indis[ix]["names"])) or ix

def fmt_indi(ix, indis, subms, notes):
    if not ix or ix not in indis:
        return f"  - {ix or '?'}: (not in GEDCOM)"
    p = indis[ix]
    nm = display_name(ix, indis)
    sub = subms.get(p["subm"], p["subm"] or ("Shifrin PDF Book" if "_PDF_" in ix else "Unspecified"))
    url = ("https://geni.com" + "/people/-/" + p["gid"]) if p["gid"] else "PDF-only (no direct Geni ID)"
    lines = [
        f"  - {nm} [{ix}]",
        f"    Geni URL: {url}",
        f"    Born:     {fmt_ev(p['birt'])}",
        f"    Died:     {fmt_ev(p['deat'])}",
    ]
    if any(p["buri"]):
        lines.append(f"    Buried:   {fmt_ev(p['buri'])}")
    if p["resi"]:
        lines.append(f"    Resided:  {'; '.join(dict.fromkeys(p['resi']))}")
    lines.append(f"    Reported: {sub}" + (f" (Last modified: {p['chan']})" if p["chan"] else ""))
    for n in p["notes"]:
        lines.append(f"    Note:     {notes.get(n, n)[:240]}")
    return "\n".join(lines)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ged", default="merged_geni_master.ged")
    ap.add_argument("--out", default="cousin_weddings_dossier.txt")
    args = ap.parse_args()

    indis, fams, subms, notes = parse_ged(args.ged)
    out = ["=== DOSSIER OF FIRST-COUSIN WEDDINGS (WHEN, WHERE, WHO REPORTED, FALLBACK PLACES) ===\n"]
    count = 0

    for fx, f in sorted(fams.items()):
        h, w = f["husb"], f["wife"]
        if not h or not w or h not in indis or w not in indis:
            continue
        if parents_of(h, indis, fams) & parents_of(w, indis, fams):
            continue  # skip sibling pairs
        shared_gps = grandparents_of(h, indis, fams) & grandparents_of(w, indis, fams)
        if not shared_gps:
            continue

        count += 1
        gp_names = ", ".join(sorted(display_name(g, indis) for g in shared_gps))
        f_sub = subms.get(f["subm"], f["subm"] or ("Shifrin PDF Book" if "_PDF_" in fx else "Inherited from spouse profile"))
        ch_names = [display_name(c, indis) for c in f["chil"]]

        out.append("=" * 78)
        out.append(f"#{count} {display_name(h, indis)} + {display_name(w, indis)}")
        out.append(f"  Shared Grandparent(s): {gp_names}")
        out.append(f"  Wedding Family ID:     {fx}")
        out.append(f"  Wedding Date/Place:    {fmt_ev(f['marr'])}")
        out.append(f"  Family Reported By:    {f_sub}" + (f" (Last modified: {f['chan']})" if f["chan"] else ""))
        out.append(f"  Children ({len(ch_names)}):          {', '.join(ch_names) if ch_names else 'None recorded'}")
        for n in f["notes"]:
            out.append(f"  Family Note:           {notes.get(n, n)[:240]}")
        out.append("\n  Spouse 1:")
        out.append(fmt_indi(h, indis, subms, notes))
        out.append("\n  Spouse 2:")
        out.append(fmt_indi(w, indis, subms, notes))
        out.append("")

    out.insert(1, f"Total first-cousin marriages detected: {count}\n")
    with open(args.out, "w", encoding="utf-8") as fp:
        fp.write("\n".join(out))
    print(f"Wrote {count} first-cousin wedding dossier entries to {args.out}")

if __name__ == "__main__":
    main()
