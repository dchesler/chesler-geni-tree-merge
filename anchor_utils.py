import os
import re

DEFAULT_MAIN_PERSON = os.environ.get("GENI_MAIN_PERSON", "David Scott Chesler")

def _norm(s):
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(s)).lower().replace("/", " ")
    return re.sub(r"\s+", " ", s).strip()

def resolve_main_context(records, main_query=None):
    query = _norm(main_query or DEFAULT_MAIN_PERSON)
    indis, fams = {}, {}
    for rec in records:
        xref = rec["xref"]
        if not xref:
            continue
        if rec["tag"] == "INDI":
            name, sex, byear, famc, fams_list = "", "", 9999, None, []
            for l in rec["lines"]:
                if l.startswith("1 NAME ") and not name:
                    name = l[7:].replace("/", "").strip()
                elif l.startswith("1 SEX "):
                    sex = l[6:].strip()
                elif l.startswith("1 FAMC @"):
                    famc = f"@{l.split('@')[1]}@"
                elif l.startswith("1 FAMS @"):
                    fams_list.append(f"@{l.split('@')[1]}@")
                elif l.startswith("2 DATE ") and byear == 9999:
                    m = re.search(r"\b(1[6789]\d{2}|20\d{2})\b", l[7:])
                    if m:
                        byear = int(m.group(1))
            indis[xref] = {"name": name, "sex": sex, "byear": byear, "famc": famc, "fams": fams_list}
        elif rec["tag"] == "FAM":
            h = next((f"@{l.split('@')[1]}@" for l in rec["lines"] if l.startswith("1 HUSB @")), None)
            w = next((f"@{l.split('@')[1]}@" for l in rec["lines"] if l.startswith("1 WIFE @")), None)
            chils = [f"@{l.split('@')[1]}@" for l in rec["lines"] if l.startswith("1 CHIL @")]
            fams[xref] = {"husb": h, "wife": w, "chils": chils}

    # Find main person xref
    main_xref = None
    for ix, info in indis.items():
        if _norm(info["name"]) == query:
            main_xref = ix
            break
    if not main_xref:
        q_toks = set(query.split())
        for ix, info in indis.items():
            if q_toks and q_toks.issubset(set(_norm(info["name"]).split())):
                main_xref = ix
                break

    father_xref, mother_xref = None, None
    oldest_sib_xref, oldest_sib_first_wife = main_xref, None

    if main_xref and main_xref in indis:
        famc = indis[main_xref]["famc"]
        if famc and famc in fams:
            father_xref = fams[famc]["husb"]
            mother_xref = fams[famc]["wife"]
            sibs = [c for c in fams[famc]["chils"] if c in indis]
            if sibs:
                sibs.sort(key=lambda x: (indis[x]["byear"], x))
                oldest_sib_xref = sibs[0]

    if oldest_sib_xref and oldest_sib_xref in indis:
        for fx in indis[oldest_sib_xref]["fams"]:
            if fx in fams and fams[fx]["wife"] and fams[fx]["wife"] != oldest_sib_xref:
                oldest_sib_first_wife = fams[fx]["wife"]
                break

    return {
        "main_xref": main_xref,
        "main_name": indis[main_xref]["name"] if main_xref in indis else (main_query or DEFAULT_MAIN_PERSON),
        "father_xref": father_xref,
        "father_name": indis[father_xref]["name"] if father_xref in indis else "",
        "mother_xref": mother_xref,
        "mother_name": indis[mother_xref]["name"] if mother_xref in indis else "",
        "gen0_anchor_xref": oldest_sib_xref or main_xref,
        "gen0_anchor_name": indis[oldest_sib_xref]["name"] if oldest_sib_xref in indis else "",
        "gen0_spouse_xref": oldest_sib_first_wife,
        "gen0_spouse_name": indis[oldest_sib_first_wife]["name"] if oldest_sib_first_wife in indis else "",
    }
