import re
from pypdf import PdfReader

def extract_page_lines_with_ids(pdf_path):
    """Extracts text lines paired with Geni profile IDs and left X-coordinate."""
    reader = PdfReader(pdf_path)
    all_items = []
    total_links = 0

    for page in reader.pages:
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

        frags = []
        def visitor(text, cm, tm, font_dict, font_size):
            if text and text.strip():
                frags.append((float(tm[5]), float(tm[4]), text))

        page.extract_text(visitor_text=visitor)

        frags.sort(key=lambda f: (-round(f[0], 1), f[1]))
        lines = []
        for y, x, txt in frags:
            if lines and abs(lines[-1][0] - y) <= 3.5:
                lines[-1][1].append((x, txt))
            else:
                lines.append([y, [(x, txt)]])

        for y, parts in lines:
            parts.sort(key=lambda p: p[0])
            clean_parts = [(p[0], p[1].strip()) for p in parts if p[1].strip()]
            if not clean_parts:
                continue
            content_x = next(
                (x for x, t in clean_parts if re.search(r"[A-Za-z0-9+]", t)),
                clean_parts[0][0]
            )
            line_str = re.sub(r"\s+", " ", " ".join(t for _, t in clean_parts)).strip()
            if not line_str or line_str.startswith(("Descendants of ", "Exported from Geni.com")):
                continue
            clean_chk = re.sub(r"^[\u2502\u251c\u2514\u2500\s]+", "", line_str).strip()
            if not (re.match(r"^\d+\.\s+", clean_chk) or clean_chk.startswith("+")):
                all_items.append((line_str, None, content_x))
                continue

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

            all_items.append((line_str, gid, content_x))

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
    cleaned_raw = re.sub(r"\b(?:Updated|Added|Last Updated)\s*:.*$", "", raw_text, flags=re.I).strip()
    parts = [p.strip() for p in cleaned_raw.split(";")]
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

    entries = []
    for line, gid, content_x in raw_items:
        clean_line = re.sub(r"^[\u2502\u251c\u2514\u2500\s]+", "", line).strip()
        if re.match(r"^\d+\.\s+", clean_line) or clean_line.startswith("+"):
            entries.append([clean_line, gid, content_x])
        elif entries:
            entries[-1][0] += " " + clean_line
            if entries[-1][1] is None and gid is not None:
                entries[-1][1] = gid

    indis, fams, gen_stack, gen_x = {}, [], {}, {}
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

    for entry, gid, content_x in entries:
        m_person = re.match(r"^(\d+)\.\s+(.+)$", entry)
        if m_person:
            gen = int(m_person.group(1))
            for g in [k for k in gen_stack if k >= gen]:
                del gen_stack[g]
                gen_x.pop(g, None)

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
            gen_x[gen] = content_x

        elif entry.startswith("+"):
            sp_raw = re.sub(r"^\+\s*", "", entry)
            ged_name, birt, deat, marr = parse_person_clause(sp_raw)
            if ged_name.lower().startswith(("unknown", "-unknown", "?")):
                continue
            sxref = resolve_xref(ged_name, gid)
            indis[sxref] = [f"1 NAME {ged_name}"] + build_event_lines("BIRT", *birt) + build_event_lines("DEAT", *deat)

            if gen_stack:
                # A '+' spouse line is indented to the right of its own spouse's generation column
                le_gens = [g for g, gx in gen_x.items() if gx <= content_x - 2.0]
                curr_gen = max(le_gens) if le_gens else min(gen_x.keys(), key=lambda g: abs(gen_x[g] - content_x))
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


