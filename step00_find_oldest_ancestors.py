import argparse
import html
import os
import re
from collections import deque

def parse_ged(path):
    txt = open(path, encoding="utf-8-sig", errors="replace").read().replace("\r\n", "\n")
    indis, fams = {}, {}
    for blk in re.split(r"(?=\n0 @)", "\n" + txt):
        b = blk.strip()
        if not b.startswith("0 @"):
            continue
        lines = b.splitlines()
        parts = lines[0].split(" ")
        xref, kind = parts[1], parts[2] if len(parts) > 2 else ""
        if kind == "INDI":
            nm = next((l[7:].replace("/", "").strip() for l in lines if l.startswith("1 NAME ")), xref)
            sex = next((l.split(" ")[2].strip() for l in lines if l.startswith("1 SEX ")), "U")
            rfn = re.search(r"1 RFN geni:(\d+)", b)
            gid = rfn.group(1) if rfn else (xref[2:-1] if re.match(r"^@I\d+@$", xref) else "")
            birt = ""
            cur = None
            for l in lines[1:]:
                p = l.split(" ", 2)
                lvl, tag, val = int(p[0]), p[1], (p[2].strip() if len(p) > 2 else "")
                if lvl == 1: cur = tag
                elif lvl == 2 and cur == "BIRT" and tag == "DATE" and not birt: birt = val
            famc = [l.split(" ")[2].strip() for l in lines if l.startswith("1 FAMC @")]
            fams_l = [l.split(" ")[2].strip() for l in lines if l.startswith("1 FAMS @")]
            indis[xref] = {"name": nm, "sex": sex, "gid": gid, "birt": birt, "famc": famc, "fams": fams_l}
        elif kind == "FAM":
            husb = next((l.split(" ")[2].strip() for l in lines if l.startswith("1 HUSB @")), None)
            wife = next((l.split(" ")[2].strip() for l in lines if l.startswith("1 WIFE @")), None)
            chils = [l.split(" ")[2].strip() for l in lines if l.startswith("1 CHIL @")]
            fams[xref] = {"husb": husb, "wife": wife, "chil": chils}
    return indis, fams

def rel_title(depth, sex):
    g = "grandfather" if sex == "M" else ("grandmother" if sex == "F" else "grandparent")
    if depth == 1:
        return "father" if sex == "M" else ("mother" if sex == "F" else "parent")
    if depth == 2:
        return g
    if depth == 3:
        return f"great {g}"
    n = depth - 2
    suf = "th" if 11 <= (n % 100) <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf} great {g}"

def path_verbiage(path_steps):
    # path_steps is list of 'father'/'mother'/'parent' from root upward
    return "your " + "'s ".join(path_steps)

def main():
    ap = argparse.ArgumentParser(description="Find oldest terminal ancestors in each bloodline and output an HTML download checklist.")
    ap.add_argument("--ged", required=True, help="Initial Geni Ancestors/Forest GEDCOM file")
    ap.add_argument("--main-person", default="David Scott Chesler")
    ap.add_argument("--out-html", default="oldest_ancestors_to_download.html")
    args = ap.parse_args()

    indis, fams = parse_ged(args.ged)
    matches = [ix for ix, d in indis.items() if args.main_person.lower() in d["name"].lower()]
    if not matches:
        raise SystemExit(f"Main person '{args.main_person}' not found in {args.ged}")
    root = matches[0]

    # BFS upward from root to collect all terminal ancestors (those with no known parents in GEDCOM)
    # Track shortest path_steps: ['father', 'mother', ...]
    q = deque([(root, [])])
    best_path = {root: []}
    terminals = {}

    while q:
        cur, steps = q.popleft()
        parents = []
        for fx in indis[cur]["famc"]:
            f = fams.get(fx)
            if not f: continue
            if f["husb"] and f["husb"] in indis: parents.append((f["husb"], "father"))
            if f["wife"] and f["wife"] in indis: parents.append((f["wife"], "mother"))
        if not parents:
            if cur != root:
                terminals[cur] = steps
            continue
        for par_id, role in parents:
            if par_id not in best_path:
                best_path[par_id] = steps + [role]
                q.append((par_id, steps + [role]))

    # Group terminal ancestors who share identical child sets (spousal pairs at end of a line)
    grouped = []
    visited = set()
    for tx in sorted(terminals.keys(), key=lambda x: (len(terminals[x]), indis[x]["name"])):
        if tx in visited:
            continue
        t_chils = frozenset(c for fx in indis[tx]["fams"] if fx in fams for c in fams[fx]["chil"])
        partner = None
        if t_chils:
            for other in terminals:
                if other != tx and other not in visited:
                    o_chils = frozenset(c for fx in indis[other]["fams"] if fx in fams for c in fams[fx]["chil"])
                    if o_chils == t_chils:
                        partner = other
                        break
        visited.add(tx)
        if partner:
            visited.add(partner)
            grouped.append([tx, partner])
        else:
            grouped.append([tx])

    geni_base = "https://geni.com" + "/people/-/"
    rows = []
    for idx, grp in enumerate(grouped, 1):
        is_pair = len(grp) == 2
        note = "<strong>Couple with identical children — choose ONE spouse to download:</strong>" if is_pair else "<strong>Single terminal ancestor — download this profile:</strong>"
        items_html = []
        for ix in grp:
            d = indis[ix]
            steps = terminals[ix]
            b_str = f"b. {html.escape(d['birt'])}" if d["birt"] else "birth date unknown"
            rel = f"your {rel_title(len(steps), d['sex'])}, {path_verbiage(steps)}"
            url = (geni_base + d["gid"]) if d["gid"] else ""
            link = f'<a href="{url}" target="_blank">{html.escape(d["name"])}</a>' if url else html.escape(d["name"])
            items_html.append(f"<li>{link} ({b_str}, {html.escape(rel)}) — <code>{html.escape(ix)}</code></li>")
        rows.append(f"<div class='card'><div class='hdr'>Line #{idx} — {note}</div><ul>{''.join(items_html)}</ul></div>")

    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Step 00: Oldest Ancestors to Download</title>
<style>
body {{ font-family: Segoe UI, Arial, sans-serif; max-width: 960px; margin: 24px auto; line-height: 1.5; color: #1e293b; }}
h1 {{ color: #0f172a; }}
.box {{ background: #f8fafc; border-left: 4px solid #2563eb; padding: 12px 16px; margin-bottom: 20px; }}
.card {{ border: 1px solid #cbd5e1; border-radius: 6px; padding: 12px 16px; margin-bottom: 12px; }}
.hdr {{ margin-bottom: 6px; color: #334155; }}
a {{ color: #1d4ed8; font-weight: 600; text-decoration: none; }}
a:hover {{ text-decoration: underline; }}
</style></head><body>
<h1>Step 00: Oldest Terminal Ancestors for {html.escape(indis[root]['name'])}</h1>
<div class="box">
  <strong>Download Instructions:</strong>
  <ol>
    <li>Click each ancestor link below to open their profile in Geni.</li>
    <li>Select <strong>Actions / Share &rarr; Export GEDCOM</strong> and choose <strong>Forest</strong> (preferred) or <strong>Descendants</strong>, saving the <code>.ged</code> into <code>inputs/</code>.</li>
    <li>If GEDCOM export is unavailable for a branch, select <strong>Print / Charts &rarr; Descendant Chart (PDF)</strong> and save the <code>.pdf</code> into <code>inputs/</code>.</li>
    <li>Record any special exclusions, placeholder/mistake profiles, or custom family nicknames in <code>errata.ini</code> before running <code>.\run_all.ps1</code>.</li>
  </ol>
</div>
{''.join(rows)}
</body></html>"""

    with open(args.out_html, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"[Step 00] Found {len(grouped)} terminal bloodline group(s). Wrote {args.out_html}")

if __name__ == "__main__":
    main()
