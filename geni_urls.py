import re
from collections import deque

def geni_url(gid):
    return "https://geni.com" + "/people/-/" + str(gid)

txt = open("merged_geni_master.ged", encoding="utf-8-sig", errors="replace").read().replace("\r\n", "\n")

indis, fams = {}, {}
for blk in re.split(r"(?=\n0 @)", "\n" + txt):
    b = blk.strip()
    if not b.startswith("0 @"):
        continue
    parts = b.splitlines()[0].split(" ")
    xref, kind = parts[1], parts[2] if len(parts) > 2 else ""
    if kind == "INDI":
        names = [l[7:].replace("/", "").strip() for l in b.splitlines() if l.startswith("1 NAME ")]
        rfn = re.search(r"1 RFN geni:(\d+)", b)
        gid = rfn.group(1) if rfn else (xref[2:-1] if re.match(r"^@I\d+@$", xref) else None)
        famc = re.findall(r"1 FAMC (@[^@]+@)", b)
        fams_l = re.findall(r"1 FAMS (@[^@]+@)", b)
        indis[xref] = {"name": " / ".join(dict.fromkeys(names)) or xref, "gid": gid, "fams": famc + fams_l}
    elif kind == "FAM":
        fams[xref] = re.findall(r"1 (?:HUSB|WIFE|CHIL) (@[^@]+@)", b)

def nearest_geni(start_xref):
    q = deque([(start_xref, 0)])
    seen = {start_xref}
    while q:
        cur, dist = q.popleft()
        if indis.get(cur, {}).get("gid"):
            return cur, indis[cur]["name"], indis[cur]["gid"], dist
        if dist >= 3:
            continue
        for fx in indis.get(cur, {}).get("fams", []):
            for nxt in fams.get(fx, []):
                if nxt not in seen:
                    seen.add(nxt)
                    q.append((nxt, dist + 1))
    return None

couples = [
    ("1. <private> Soskin + Leah (Lilly) Merrian", "@I6000000001052413350@", "@I6000000001052413302@"),
    ("2. Dinah Shifrin + Zalmon Shefrin", "@I_PDF_P4_584@", "@I_PDF_P4_585@"),
    ("3. Laya Shiffrin + Nathan Shifrin, Jr.", "@I_PDF_P4_135@", "@I_PDF_P4_136@"),
    ("4. Nathan Shifrin, Sr + Minnie Shifrin", "@I_PDF_P4_191@", "@I_PDF_P4_192@"),
    ("5. Nisson Shifrin + Gesha Laya Shifrin", "@I_PDF_P4_555@", "@I_PDF_P4_556@"),
    ("6. Sarah (Shifrin) Czesler + Morris Shifrin", "@I5544980500060079501@", "@I_PDF_P4_314@"),
    ("7. William Cohan Doneger + Gertrude Shifrin", "@I_PDF_P4_700@", "@I_PDF_P4_701@"),
    ("8. Yankif Shifrin + Henya Shifrin", "@I_PDF_P4_389@", "@I_PDF_P4_369@"),
]

out = ["=== COPY-PASTE GENI URLS FOR ALL 8 FIRST-COUSIN MARRIAGES ===\n"]
for title, x1, x2 in couples:
    out.append(title)
    for ix in (x1, x2):
        info = indis.get(ix)
        if not info:
            out.append(f"  - {ix}: not found")
            continue
        if info["gid"]:
            out.append(f"  - {info['name']} [{ix}]:")
            out.append(f"    {geni_url(info['gid'])}")
        else:
            anc = nearest_geni(ix)
            if anc:
                gx, gname, gid, hops = anc
                out.append(f"  - {info['name']} [{ix}] -> nearest Geni anchor ({hops} hop(s)): {gname} [{gx}]:")
                out.append(f"    {geni_url(gid)}")
            else:
                out.append(f"  - {info['name']} [{ix}]: no Geni anchor within 3 hops")
    out.append("")

with open("geni_first_cousin_urls.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(out))
print("Wrote geni_first_cousin_urls.txt")
