import re
from pypdf import PdfReader

def extract_page_lines_with_ids(pdf_path):
    """Extracts text lines paired with any Geni profile IDs at the same Y-coordinate."""
    reader = PdfReader(pdf_path)
    all_items = []  # list of (text, matched_geni_id_or_None)
    total_links = 0

    for page in reader.pages:
        # 1. Collect clickable Geni link annotations with their vertical midpoint Y
        page_links = []
        annots = page.get("/Annots")
        if annots:
            for annot in annots:
                obj = annot.get_object()
                uri = obj.get("/A", {}).get("/URI", "")
                rect = obj.get("/Rect")
                if uri and rect and "geni.com" in str(uri):
                    m = re.search(r"(\d{10,22})", str(uri))
                    if m:
                        y_mid = (float(rect[1]) + float(rect[3])) / 2.0
                        x_left = float(rect[0])
                        page_links.append([y_mid, x_left, m.group(1), False])
                        total_links += 1

        # 2. Extract text fragments with their exact (x, y) PDF coordinates
        frags = []
        def visitor(text, cm, tm, font_dict, font_size):
            if text and text.strip():
                frags.append((float(tm[5]), float(tm[4]), text))

        page.extract_text(visitor_text=visitor)

        # Group fragments into horizontal lines (within 3.5pt vertical tolerance)
        frags.sort(key=lambda f: (-round(f[0], 1), f[1]))
        lines = []
        for y, x, txt in frags:
            if lines and abs(lines[-1][0] - y) <= 3.5:
                lines[-1][1].append((x, txt))
            else:
                lines.append([y, [(x, txt)]])

        for y, parts in lines:
            parts.sort(key=lambda p: p[0])
            line_str = " ".join(p[1].strip() for p in parts if p[1].strip())
            line_str = re.sub(r"\s+", " ", line_str).strip()
            if not line_str or line_str.startswith(("Descendants of ", "Exported from Geni.com")):
                continue

            # Match closest unused Geni link within 5pt vertically
            best_link = None
            best_dist = 6.0
            for lk in page_links:
                if not lk[3]:
                    dist = abs(lk[0] - y)
                    if dist < best_dist:
                        best_dist = dist
                        best_link = lk
            gid = None
            if best_link is not None:
                best_link[3] = True
                gid = best_link[2]

            all_items.append((line_str, gid))

    return all_items, total_links

def split_date_place(clause):
    txt = clause.strip()
    m = re.match(
        r"^((?:circa\s+|before\s+|after\s+)?(?:[A-Za-z]+\s+\d{1,2},\s+\d{4}|[A-Za-z]+\s+\d{4}|\d{4}))(?:,\s*(.+))?$",
        txt
    )
    if m:
        return m.group(1).strip(), (m.group(2) or "").strip()
    if re.search(r"\d{4}", txt):
        return txt, ""
    return "", txt

def parse_person_clause(raw_text):
    birt_d, birt_p, deat_d, deat_p, marr_d, marr_p = "", "", "", "", "", ""
    parts = [p.strip() for p in raw_text.split(";")]
    name_part = parts[0]

    bm = re.search(r"\bb\.\s+(.+)$", name_part)
    if bm:
        birt_d, birt_p = split_date_place(bm.group(1))
        name_part = name_part[:bm.start()].strip()

    for p in parts[1:]:
        if p.startswith("d."):
            deat_d, deat_p = split_date_place(p[2:])
        elif p.startswith("m."):
            marr_d, marr_p = split_date_place(p[2:])

    clean = re.sub(r"\s*\([^)]*\)", "", name_part).strip()
    tokens = clean.split()
    if len(tokens) >= 2 and tokens[-1].lower() not in ("unknown", "?", "nn"):
        ged_name = f"{' '.join(tokens[:-1])} /{tokens[-1]}/"
    else:
        ged_name = name_part or "Unknown"

    return ged_name, (birt_d, birt_p), (deat_d, deat_p), (marr_d, marr_p)

def build_event_lines(tag, date_val, place_val):
    lines = []
    if date_val or place_val:
        lines.append(f"1 {tag}")
        if date_val:
            lines.append(f"2 DATE {date_val}")
        if place_val:
            lines.append(f"2 PLAC {place_val}")
    return lines

def parse_descendant_pdf(pdf_path, prefix):
    raw_items, total_links = extract_page_lines_with_ids(pdf_path)

    # Merge wrapped continuation lines onto their parent/spouse entry, keeping the primary line's Geni ID
    entries = []
    for line, gid in raw_items:
        if re.match(r"^\d+\.\s+", line) or line.startswith(("└ +", "+")):
            entries.append([line, gid])
        elif entries:
            entries[-1][0] += " " + line
            if entries[-1][1] is None and gid is not None:
                entries[-1][1] = gid

    indis, fams, gen_stack = {}, [], {}
    used_gids = set()
    matched_count, counter = 0, 1

    def resolve_xref(raw_name, gid):
        nonlocal matched_count, counter
        low = raw_name.strip().lower()
        if gid and gid not in used_gids and not low.startswith(("unknown", "-unknown", "?")):
            used_gids.add(gid)
            matched_count += 1
            return f"@I{gid}@"
        counter += 1
        return f"@I_PDF_{prefix}_{counter}@"

    for entry, gid in entries:
        m_person = re.match(r"^(\d+)\.\s+(.+)$", entry)
        if m_person:
            gen = int(m_person.group(1))
            ged_name, birt, deat, _ = parse_person_clause(m_person.group(2))
            pxref = resolve_xref(ged_name, gid)
            indis[pxref] = [f"1 NAME {ged_name}"] + build_event_lines("BIRT", *birt) + build_event_lines("DEAT", *deat)

            if gen > 1 and (gen - 1) in gen_stack:
                _, parent_fam = gen_stack[gen - 1]
                for f in fams:
                    if f[0] == parent_fam and pxref not in f[3]:
                        f[3].append(pxref)

            fam_xref = f"@F_PDF_{prefix}_{len(fams) + 1}@"
            fams.append((fam_xref, pxref, None, [], ("", "")))
            gen_stack[gen] = (pxref, fam_xref)

        elif entry.startswith(("└ +", "+")):
            sp_raw = re.sub(r"^└?\s*\+\s*", "", entry)
            ged_name, birt, deat, marr = parse_person_clause(sp_raw)
            if ged_name.lower().startswith(("unknown", "-unknown", "?")):
                continue
            sxref = resolve_xref(ged_name, gid)
            indis[sxref] = [f"1 NAME {ged_name}", "1 SEX F"] + build_event_lines("BIRT", *birt) + build_event_lines("DEAT", *deat)

            if gen_stack:
                curr_gen = max(gen_stack.keys())
                primary_xref, primary_fam = gen_stack[curr_gen]
                for idx, f in enumerate(fams):
                    if f[0] == primary_fam:
                        if f[2] is None:
                            fams[idx] = (f[0], f[1], sxref, f[3], marr)
                        else:
                            new_fam = f"@F_PDF_{prefix}_{len(fams) + 1}@"
                            fams.append((new_fam, primary_xref, sxref, [], marr))
                            gen_stack[curr_gen] = (primary_xref, new_fam)
                        break

    return indis, fams, matched_count, total_links
