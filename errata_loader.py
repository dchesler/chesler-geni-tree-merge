import configparser
import os

def load_errata(ini_path="errata.ini"):
    cfg = configparser.ConfigParser(strict=False)
    cfg.optionxform = str  # preserve case of @I_XREF@ keys
    if os.path.exists(ini_path):
        cfg.read(ini_path, encoding="utf-8-sig")
    return cfg

def get_custom_nicknames(ini_path="errata.ini"):
    cfg = load_errata(ini_path)
    return dict(cfg["custom_nicknames"]) if "custom_nicknames" in cfg else {}

def get_highlight_ids(ini_path="errata.ini"):
    cfg = load_errata(ini_path)
    if "highlight_focus_ids" not in cfg:
        return set()
    return {k.strip("@") for k in cfg["highlight_focus_ids"].keys() if k.strip()}

def get_do_not_merge_pairs(ini_path="errata.ini"):
    cfg = load_errata(ini_path)
    pairs = set()
    if "do_not_merge_pairs" in cfg:
        for k, v in cfg["do_not_merge_pairs"].items():
            a, b = k.strip(), v.strip()
            if a and b:
                pairs.add(frozenset((a, b)))
    return pairs

def get_clean_exclusions(ini_path="errata.ini"):
    cfg = load_errata(ini_path)
    prefixes, patterns = [], []
    if "step0_clean_exclusions" in cfg:
        sec = cfg["step0_clean_exclusions"]
        prefixes = [x.strip() for x in sec.get("exclude_name_prefixes", "").split(",") if x.strip()]
        patterns = [x.strip() for x in sec.get("exclude_notes_patterns", "").split(",") if x.strip()]
    return prefixes, patterns

def get_pdf_to_geni_bridges(ini_path="errata.ini"):
    cfg = load_errata(ini_path)
    bridges = []
    if "pdf_to_geni_bridges" in cfg:
        for target_xref, pdf_name in cfg["pdf_to_geni_bridges"].items():
            tx = target_xref.strip()
            toks = [t for t in pdf_name.strip().lower().split() if t]
            if tx and len(toks) >= 2:
                bridges.append((tx, (toks[0], toks[-1])))
    return bridges

def get_verified_large_gap_pairs(ini_path="errata.ini"):
    cfg = load_errata(ini_path)
    pairs = []
    if "verified_large_gap_pairs" in cfg:
        for k, v in cfg["verified_large_gap_pairs"].items():
            a = k.strip().lower()
            for sp in v.split(","):
                b = sp.strip().lower()
                if a and b:
                    pairs.append((a, b))
    return pairs

def get_step0_strip_rules(ini_path="errata.ini"):
    cfg = load_errata(ini_path)
    strip_spouses_of = set()
    drop_token_sets = []
    if "step0_strip_spouses_of" in cfg:
        strip_spouses_of = {k.strip() for k in cfg["step0_strip_spouses_of"].keys() if k.strip()}
    if "step0_drop_records_matching" in cfg:
        for _, val in cfg["step0_drop_records_matching"].items():
            toks = [t.strip().lower() for t in val.split(",") if t.strip()]
            if toks:
                drop_token_sets.append(toks)
    return strip_spouses_of, drop_token_sets


