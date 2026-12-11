import html
import os
import re
from collections import defaultdict, deque
from gedcom_io import parse_gedcom

GENI_BASE = "https://geni.com" + "/people/-/"

def parse_tree(ged_path):
    records = parse_gedcom(ged_path)
    indis, fams = {}, {}
    for r in records:
        x = r["xref"]
        if not x:
            continue
        if r["tag"] == "INDI":
            name, birt, deat, rfn = "", "", "", ""
            notes, famc, fams_l = [], [], []
            cur = None
            for l in r["lines"]:
                p = l.split(" ", 2)
                lvl, tag, val = int(p[0]), p[1], (p[2].strip() if len(p) > 2 else "")
                if lvl == 1:
                    cur = tag
                    if tag == "NAME" and not name:
                        name = val.replace("/", "").strip()
                    elif tag == "RFN" and val.startswith("geni:"):
                        rfn = val.split(":", 1)[1].strip()
                    elif tag == "NOTE":
                        notes.append(val)
                    elif tag == "FAMC" and val.startswith("@"):
                        famc.append(val)
                    elif tag == "FAMS" and val.startswith("@"):
                        fams_l.append(val)
                elif lvl == 2:
                    if cur == "BIRT" and tag == "DATE" and not birt:
                        birt = val
                    elif cur == "DEAT" and tag == "DATE" and not deat:
                        deat = val
                    elif cur == "NOTE" and tag in ("CONT", "CONC"):
                        notes.append(val)
            m_id = re.match(r"^@I(\d+)@$", x)
            geni_id = rfn or (m_id.group(1) if m_id else "")
            indis[x] = {
                "xref": x,
                "name": name or x,
                "birt": birt,
                "deat": deat,
                "geni_id": geni_id,
                "has_rfn": bool(rfn),
                "famc": famc,
                "fams": fams_l,
                "notes": " ".join(notes).strip(),
            }
        elif r["tag"] == "FAM":
            husb, wife, chils = None, None, []
            for l in r["lines"]:
                if l.startswith("1 HUSB @"):
                    husb = l.split(" ", 2)[2].strip()
                elif l.startswith("1 WIFE @"):
                    wife = l.split(" ", 2)[2].strip()
                elif l.startswith("1 CHIL @"):
                    chils.append(l.split(" ", 2)[2].strip())
            fams[x] = {"husb": husb, "wife": wife, "chil": chils}
    return indis, fams

def build_adj(indis, fams):
    adj = defaultdict(set)
    for fx, f in fams.items():
        members = [m for m in ([f["husb"], f["wife"]] + f["chil"]) if m and m in indis]
        for u in members:
            for v in members:
                if u != v:
                    adj[u].add(v)
    return adj

def nearest_geni_anchor(start_ix, indis, adj):
    q = deque([(start_ix, 0)])
    seen = {start_ix}
    while q:
        cur, d = q.popleft()
        if cur != start_ix and indis[cur]["geni_id"]:
            return indis[cur], d
        for nxt in adj.get(cur, ()):
            if nxt not in seen:
                seen.add(nxt)
                q.append((nxt, d + 1))
    return None, None

def fmt_dates(p):
    parts = []
    if p["birt"]:
        parts.append(f"b. {p['birt']}")
    if p["deat"]:
        parts.append(f"d. {p['deat']}")
    return ", ".join(parts) if parts else "dates unknown"

def main():
    ged_path = "merged_geni_master.ged"
    indis, fams = parse_tree(ged_path)
    adj = build_adj(indis, fams)

    manual_missing = []
    pdf_missing = []
    placeholders = []
    pdf_linked_only = []

    for ix, p in sorted(indis.items(), key=lambda kv: (kv[1]["name"].lower(), kv[0])):
        if ix.startswith("@I_PLACEHOLDER_"):
            placeholders.append(p)
        elif not p["geni_id"]:
            if ix.startswith("@I_PDF_"):
                pdf_missing.append(p)
            else:
                manual_missing.append(p)
        elif not p["has_rfn"]:
            pdf_linked_only.append(p)

    # Write plain-text report
    lines = [
        "PEOPLE NOT DOWNLOADED / EXPORTED / EXTRACTED FROM GENI",
        "=" * 64,
        f"1. Manual Bridge / Custom Profiles (must add to Geni): {len(manual_missing)}",
        f"2. Unlinked PDF Book Profiles (must add/merge in Geni): {len(pdf_missing)}",
        f"3. Auto-Generated Unknown Parent Placeholders:          {len(placeholders)}",
        f"4. PDF Profiles WITH Geni ID (on Geni, no .ged export): {len(pdf_linked_only)}",
        "",
    ]

    def describe_person(p):
        anchor, hops = nearest_geni_anchor(p["xref"], indis, adj)
        anc_txt = (
            f"{anchor['name']} ({GENI_BASE}{anchor['geni_id']}, {hops} hop{'s' if hops != 1 else ''} away)"
            if anchor else "No connected Geni profile found"
        )
        out = [f"- {p['name']} [{p['xref']}] ({fmt_dates(p)})", f"    Nearest Geni profile: {anc_txt}"]
        if p["notes"]:
            out.append(f"    Note: {p['notes'][:180]}")
        return "\n".join(out)

    lines.append("=== 1. MANUAL BRIDGE / CUSTOM PROFILES TO ADD TO GENI ===")
    lines.extend(describe_person(p) for p in manual_missing)
    lines.append("")
    lines.append("=== 2. UNLINKED PDF PROFILES TO ADD TO GENI ===")
    lines.extend(describe_person(p) for p in pdf_missing)

    with open("missing_from_geni.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    # Write clickable HTML checklist
    def html_rows(plist):
        rows = []
        for p in plist:
            anchor, hops = nearest_geni_anchor(p["xref"], indis, adj)
            if anchor:
                url = f"{GENI_BASE}{anchor['geni_id']}"
                anc_html = f'<a href="{url}" target="_blank">{html.escape(anchor["name"])}</a> ({hops} hop{"s" if hops != 1 else ""})'
            else:
                anc_html = "<em>None connected</em>"
            note_html = f"<br><small>{html.escape(p['notes'][:200])}</small>" if p["notes"] else ""
            rows.append(
                f"<tr><td><strong>{html.escape(p['name'])}</strong><br><code>{html.escape(p['xref'])}</code></td>"
                f"<td>{html.escape(fmt_dates(p))}</td>"
                f"<td>{anc_html}{note_html}</td></tr>"
            )
        return "\n".join(rows)

    html_doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>People Missing From Geni</title>
<style>
body {{ font-family: Segoe UI, Arial, sans-serif; max-width: 1050px; margin: 24px auto; color: #1e293b; }}
table {{ border-collapse: collapse; width: 100%; margin-bottom: 28px; }}
th, td {{ border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; vertical-align: top; }}
th {{ background: #f1f5f9; }}
a {{ color: #1d4ed8; font-weight: 600; text-decoration: none; }}
a:hover {{ text-decoration: underline; }}
</style></head><body>
<h1>People Not Downloaded / Extracted From Geni</h1>
<p><strong>Manual Bridge Profiles to Add:</strong> {len(manual_missing)} &nbsp;|&nbsp;
<strong>Unlinked PDF Profiles to Add:</strong> {len(pdf_missing)} &nbsp;|&nbsp;
<strong>PDF Profiles Already Linked on Geni (no GEDCOM export):</strong> {len(pdf_linked_only)}</p>
<h2>1. Manual Bridge &amp; Custom Profiles ({len(manual_missing)})</h2>
<table><tr><th>Person</th><th>Dates</th><th>Nearest Geni Relative (Click to Open Branch)</th></tr>
{html_rows(manual_missing)}
</table>
<h2>2. Unlinked PDF Book Profiles ({len(pdf_missing)})</h2>
<table><tr><th>Person</th><th>Dates</th><th>Nearest Geni Relative (Click to Open Branch)</th></tr>
{html_rows(pdf_missing)}
</table>
</body></html>"""

    with open("missing_from_geni.html", "w", encoding="utf-8") as f:
        f.write(html_doc)

    print(f"Wrote missing_from_geni.txt and missing_from_geni.html")
    print(f"  - Manual bridge profiles to add: {len(manual_missing)}")
    print(f"  - Unlinked PDF profiles to add:  {len(pdf_missing)}")
    print(f"  - PDF profiles with Geni ID:     {len(pdf_linked_only)}")

if __name__ == "__main__":
    main()