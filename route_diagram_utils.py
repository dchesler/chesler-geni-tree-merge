import html
import re

ROUTE_PALETTE = [
    ("Gold", "#eab308", "#854d0e"),
    ("Purple", "#7e22ce", "#581c87"),
    ("Green", "#16a34a", "#14532d"),
    ("Orange", "#ea580c", "#7c2d12"),
    ("Cyan", "#0891b2", "#164e63"),
    ("Magenta", "#c026d3", "#701a75"),
]

def group_routes_by_divergence(selected_routes, min_shared_nodes=4):
    ordered = sorted(selected_routes, key=lambda t: (len(t[1]), t[0]))
    groups = []
    for r_num, xrefs in ordered:
        indis_seq = [x for x in xrefs if x.startswith("@I")]
        placed = False
        for grp in groups:
            ref = grp["prefix"]
            shared = 0
            while shared < len(ref) and shared < len(indis_seq) and ref[shared] == indis_seq[shared]:
                shared += 1
            if shared >= min_shared_nodes:
                grp["members"].append((r_num, xrefs))
                placed = True
                break
        if not placed:
            groups.append({"main_num": len(groups) + 1, "prefix": indis_seq, "members": [(r_num, xrefs)]})

    labeled = []
    c_idx = 0
    for grp in groups:
        m_list = grp["members"]
        for sub_i, (r_num, xrefs) in enumerate(m_list):
            code = f"R{grp['main_num']}" if len(m_list) == 1 else f"R{grp['main_num']}{chr(ord('a') + sub_i)}"
            cname, stroke, font_col = ROUTE_PALETTE[c_idx % len(ROUTE_PALETTE)]
            c_idx += 1
            labeled.append((code, cname, stroke, font_col, r_num, xrefs))
    return labeled

def append_legend_svg(src_svg, dst_svg, legend_entries, title="Legend: Highlighted Connection Routes"):
    svg = open(src_svg, encoding="utf-8").read()
    svg = re.sub(r'<g id="route_legend"[\s\S]*?</g>\s*</svg>', '</svg>', svg)
    vb = re.search(r'viewBox="([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)"', svg)
    if vb:
        x0, y0, w, h = map(float, vb.groups())
        max_chars = max([len(title)] + [len(txt) for _, txt in legend_entries])
        needed_box_w = max(720.0, max_chars * 7.6 + 96.0)
        new_w = max(w, needed_box_w + 48.0)
        pad_h = 56.0 + len(legend_entries) * 22.0
        new_h = h + pad_h

        svg = svg.replace(vb.group(0), f'viewBox="{x0} {y0} {new_w} {new_h}"')
        svg = re.sub(r'width="[0-9.]+pt"', f'width="{new_w}pt"', svg, count=1)
        svg = re.sub(r'height="[0-9.]+pt"', f'height="{new_h}pt"', svg, count=1)

        ly = y0 + h + 16
        lx = x0 + 24
        box_w = min(new_w - 48.0, needed_box_w)
        box_h = 38 + len(legend_entries) * 22
        esc_title = html.escape(title)
        rows = [
            f'<g id="route_legend" transform="translate({lx}, {ly})">',
            f'  <rect x="0" y="0" width="{box_w}" height="{box_h}" rx="10" fill="#f8fafc" stroke="#94a3b8" stroke-width="1.6"/>',
            f'  <text x="18" y="26" font-family="Segoe UI, Arial" font-size="15" font-weight="bold" fill="#0f172a">{esc_title}</text>'
        ]
        for idx, (col, txt) in enumerate(legend_entries):
            ry = 50 + idx * 22
            esc_txt = html.escape(txt).replace("-&gt;", "&#8594;")
            rows.append(f'  <line x1="18" y1="{ry - 5}" x2="54" y2="{ry - 5}" stroke="{col}" stroke-width="4.2"/>')
            rows.append(f'  <text x="66" y="{ry}" font-family="Segoe UI, Arial" font-size="13.5" fill="#0f172a">{esc_txt}</text>')
        rows.append('</g>\n</svg>')
        svg = svg.replace('</svg>', '\n'.join(rows))
    open(dst_svg, "w", encoding="utf-8").write(svg)