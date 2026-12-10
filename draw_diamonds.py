from errata_loader import get_custom_nicknames
import argparse
import html
import re
from find_diamonds import find_diamonds, parse_gedcom


def display_first(indi):
    if not indi or not indi["name"]:
        return "?"
    raw = indi["name"]
    m = re.match(r"^(.*?)\s*/([^/]*)/", raw)
    g = m.group(1).strip() if m else raw.replace("/", "").strip()
    if g.startswith("["):
        return "[Child?]"
    # Prefer quoted or parenthetical nickname (e.g., Betty, Buddy, Billy Boy, Little Peggy)
    nick = re.search(r'["(]([^")]+)[")]', g)
    if nick:
        return nick.group(1).strip()
    return g.split()[0] if g else "?"


def surname_of(indi):
    if not indi or not indi["name"]:
        return "?"
    m = re.search(r"/([^/]*)/", indi["name"])
    if m and m.group(1).strip():
        return m.group(1).strip()
    parts = indi["name"].replace("/", "").strip().split()
    return parts[-1] if parts else "?"


def render_diamond_svg(corners, sides, indis, fams, out_path):
    colors = ["#8b1e1e", "#1d4ed8", "#15803d", "#7e22ce"]  # Top, Right, Bottom, Left
    L, R, M = 245, 755, 500
    ns = "http://" + "www.w3.org" + "/2000/svg"

    svg = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="{ns}" viewBox="0 0 1000 1000" width="1000" height="1000">',
        '  <rect width="1000" height="1000" fill="#ffffff"/>',
        '  <g transform="rotate(45 500 500)" font-family="Segoe UI, Arial, sans-serif">',
    ]

    # Collect the 2 corner children participating in the diamond sides for each corner
    used_children = [set() for _ in range(4)]
    for i, (sf_id, u_id, v_id) in enumerate(sides):
        used_children[i].add(u_id)
        used_children[(i + 1) % 4].add(v_id)

    corner_geom = [
        (L, L, (L, M - 42), (M - 42, L), -26, -26, -48, -48, (0, +1), (+1, 0), (-16, 0), (0, -14)),
        (R, L, (M + 42, L), (R, M - 42), +26, -26, +48, -48, (-1, 0), (0, +1), (0, -14), (+16, 0)),
        (R, R, (R, M + 42), (M + 42, R), +26, +26, +48, +48, (0, -1), (-1, 0), (+16, 0), (0, +22)),
        (L, R, (M - 42, R), (L, M + 42), -26, +26, -48, +48, (+1, 0), (0, -1), (0, +22), (-16, 0)),
    ]

    for i, gf_id in enumerate(corners):
        col = colors[i]
        cx, cy, p_prev, p_next, sdx, sdy, ldx, ldy, d1, d2, off1, off2 = corner_geom[i]
        gf = fams[gf_id]
        s1 = surname_of(indis.get(gf["husb"]))
        s2 = surname_of(indis.get(gf["wife"]))
        svg.append(
            f'    <polyline points="{p_prev[0]},{p_prev[1]} {cx},{cy} {p_next[0]},{p_next[1]}" '
            f'fill="none" stroke="{col}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>'
        )
        svg.append(
            f'    <line x1="{cx}" y1="{cy}" x2="{cx + sdx}" y2="{cy + sdy}" '
            f'stroke="{col}" stroke-width="4" stroke-linecap="round"/>'
        )
        tx, ty = cx + ldx, cy + ldy
        svg.append(
            f'    <text x="{tx}" y="{ty}" transform="rotate(-45 {tx} {ty})" '
            f'fill="{col}" font-size="18" font-weight="700" text-anchor="middle">'
            f'<tspan x="{tx}" dy="-4">{html.escape(s1)}</tspan>'
            f'<tspan x="{tx}" dy="21">{html.escape(s2)}</tspan></text>'
        )

        # Draw extra siblings from this corner couple along the two corner arms
        extras = [c for c in gf["chil"] if c not in used_children[i] and c in indis]
        for idx_e, cid in enumerate(extras):
            step = 58 + (idx_e // 2) * 52
            if idx_e % 2 == 0:
                px, py = cx + d1[0] * step, cy + d1[1] * step
                lx, ly = px + off1[0], py + off1[1]
            else:
                px, py = cx + d2[0] * step, cy + d2[1] * step
                lx, ly = px + off2[0], py + off2[1]
            ename = display_first(indis[cid])
            svg.append(f'    <circle cx="{px}" cy="{py}" r="3.5" fill="{col}"/>')
            svg.append(
                f'    <text x="{lx}" y="{ly}" transform="rotate(-45 {lx} {ly})" '
                f'fill="{col}" font-size="14" font-weight="500" text-anchor="middle">{html.escape(ename)}</text>'
            )

    side_geom = [
        ((M - 42, L), (M + 42, L), (M, L), (M, L + 85), (M, L + 125)),
        ((R, M - 42), (R, M + 42), (R, M), (R - 85, M), (R - 125, M)),
        ((M + 42, R), (M - 42, R), (M, R), (M, R - 85), (M, R - 125)),
        ((L, M + 42), (L, M - 42), (L, M), (L + 85, M), (L + 125, M)),
    ]
    spouse_offsets = [
        ((-10, -14), (+10, -14)),
        ((+18, -10), (+18, +10)),
        ((+10, +24), (-10, +24)),
        ((-18, +10), (-18, -10)),
    ]

    for i, (sf_id, u_id, v_id) in enumerate(sides):
        col_u, col_v = colors[i], colors[(i + 1) % 4]
        pu, pv, pmid, ptip, pcousin = side_geom[i]
        (dux, duy), (dvx, dvy) = spouse_offsets[i]
        u_name = display_first(indis.get(u_id))
        v_name = display_first(indis.get(v_id))
        cousins = [display_first(indis.get(cid)) for cid in fams[sf_id]["chil"]]

        svg.append(f'    <line x1="{pu[0]}" y1="{pu[1]}" x2="{pmid[0]}" y2="{pmid[1]}" stroke="{col_u}" stroke-width="4" stroke-linecap="round"/>')
        svg.append(f'    <line x1="{pv[0]}" y1="{pv[1]}" x2="{pmid[0]}" y2="{pmid[1]}" stroke="{col_v}" stroke-width="4" stroke-linecap="round"/>')
        svg.append(f'    <line x1="{pmid[0]}" y1="{pmid[1]}" x2="{ptip[0]}" y2="{ptip[1]}" stroke="{col_u}" stroke-width="4" stroke-linecap="round"/>')

        ux, uy = pu[0] + dux, pu[1] + duy
        vx, vy = pv[0] + dvx, pv[1] + dvy
        svg.append(f'    <text x="{ux}" y="{uy}" transform="rotate(-45 {ux} {uy})" fill="{col_u}" font-size="16" font-weight="600" text-anchor="middle">{html.escape(u_name)}</text>')
        svg.append(f'    <text x="{vx}" y="{vy}" transform="rotate(-45 {vx} {vy})" fill="{col_v}" font-size="16" font-weight="600" text-anchor="middle">{html.escape(v_name)}</text>')

        cx_in, cy_in = pcousin
        svg.append(f'    <text x="{cx_in}" y="{cy_in}" transform="rotate(-45 {cx_in} {cy_in})" fill="#111827" font-size="16" font-weight="600" text-anchor="middle">')
        start_y = -((len(cousins) - 1) * 11)
        for idx_c, cname in enumerate(cousins):
            svg.append(f'      <tspan x="{cx_in}" dy="{start_y if idx_c == 0 else 22}">{html.escape(cname)}</tspan>')
        svg.append("    </text>")

    svg.append("  </g>")
    svg.append("</svg>")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(svg))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ged", default="merged_geni_master.ged")
    ap.add_argument("--out-prefix", default="diamond")
    args = ap.parse_args()
    indis, fams = parse_gedcom(args.ged)
    diamonds = find_diamonds(indis, fams)
    for idx, (corners, sides) in enumerate(diamonds, 1):
        out_svg = f"{args.out_prefix}_{idx}.svg"
        render_diamond_svg(corners, sides, indis, fams, out_svg)
        print(f"Wrote {out_svg}")


if __name__ == "__main__":
    main()

