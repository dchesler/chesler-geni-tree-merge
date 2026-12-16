import argparse
import math
import os
import re
import subprocess
import tempfile
from PIL import Image, ImageChops

# Explicit 16-color palette: 6-step grayscale ramp for smooth anti-aliased text + 10 exact diagram colors
FIXED_16_HEX = [
    "#ffffff",  # 0: white background
    "#000000",  # 1: crisp black text
    "#262626",  # 2: very dark gray text anti-aliasing
    "#595959",  # 3: mid-dark gray text & child lines
    "#999999",  # 4: mid-light gray text anti-aliasing
    "#d4d4d4",  # 5: light gray anti-aliasing & ovals
    "#f8fafc",  # 6: box fill
    "#fef08a",  # 7: focal highlight fill
    "#eab308",  # 8: B1 Gold
    "#7e22ce",  # 9: B2 Purple
    "#16a34a",  # 10: B3 Green
    "#ea580c",  # 11: B4 Orange
    "#0891b2",  # 12: B5a Cyan
    "#c026d3",  # 13: B5b Magenta
    "#1d4ed8",  # 14: Husband blue
    "#be185d",  # 15: Wife pink
]

def build_fixed_palette_image():
    pal_img = Image.new("P", (1, 1))
    flat_rgb = []
    for hx in FIXED_16_HEX:
        hx = hx.lstrip("#")
        flat_rgb.extend([int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)])
    flat_rgb.extend([0, 0, 0] * (256 - len(FIXED_16_HEX)))
    pal_img.putpalette(flat_rgb)
    return pal_img

def _render_once(svg_path, png_path, width_px, browser, pal_ref):
    tmp_png = tempfile.mktemp(suffix=".png")
    tmp_html = tempfile.mktemp(suffix=".html")
    try:
        if browser:
            svg_txt = open(svg_path, encoding="utf-8").read()
            vb = re.search(r'viewBox="([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)"', svg_txt)
            if vb:
                _, _, vw, vh = map(float, vb.groups())
                height_px = int(round(width_px * (vh / max(vw, 1.0)))) + 24
            else:
                height_px = 1400

            scaled_svg = re.sub(
                r'<svg\b[^>]*>',
                lambda m: re.sub(r'\s+(width|height)="[^"]*"', '', m.group(0))[:-1] + f' width="{width_px}px" height="{height_px - 24}px">',
                svg_txt,
                count=1,
            )
            html_wrap = f'<!DOCTYPE html><html><body style="margin:0;padding:0;background:#fff;overflow:hidden;">{scaled_svg}</body></html>'
            with open(tmp_html, "w", encoding="utf-8") as fh:
                fh.write(html_wrap)

            abs_html = "file:///" + os.path.abspath(tmp_html).replace("\\", "/")
            subprocess.run(
                [
                    browser,
                    "--headless=new",
                    "--disable-gpu",
                    "--hide-scrollbars",
                    "--force-device-scale-factor=1.25",
                    f"--window-size={width_px},{height_px}",
                    f"--screenshot={tmp_png}",
                    abs_html,
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            im = Image.open(tmp_png).convert("RGB")
            if im.width != width_px:
                target_h = int(round(im.height * (width_px / float(im.width))))
                im = im.resize((width_px, target_h), Image.Resampling.BILINEAR)

            bg = Image.new("RGB", im.size, (255, 255, 255))
            bbox = ImageChops.difference(im, bg).getbbox()
            if bbox:
                pad = 16
                x0 = max(0, bbox[0] - pad)
                y0 = max(0, bbox[1] - pad)
                x1 = min(im.width, bbox[2] + pad)
                y1 = min(im.height, bbox[3] + pad)
                im = im.crop((x0, y0, x1, y1))
        else:
            dot_path = os.path.splitext(svg_path)[0] + ".dot"
            subprocess.run(["dot", "-Tpng", "-Gdpi=150", dot_path, "-o", tmp_png], check=True)
            im = Image.open(tmp_png).convert("RGB")

        px = im.load()
        for y in range(im.height):
            for x in range(im.width):
                r, g, b = px[x, y]
                if max(r, g, b) - min(r, g, b) < 38:
                    lum = (77 * r + 150 * g + 29 * b) >> 8
                    px[x, y] = (lum, lum, lum)

        pal_im = im.quantize(palette=pal_ref, dither=Image.Dither.NONE)
        pal_im.save(png_path, format="PNG", optimize=True)
        kb = os.path.getsize(png_path) / 1024.0
        return pal_im.width, pal_im.height, kb
    finally:
        for p in (tmp_png, tmp_html):
            if os.path.exists(p):
                os.remove(p)

def svg_to_16color_png(svg_path, png_path, width_px=3400, colors=16, max_kb=100.0, min_width=1000):
    browser = next(
        (p for p in [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        ] if os.path.exists(p)),
        None,
    )
    pal_ref = build_fixed_palette_image()
    cur_w = width_px
    attempt = 0

    while True:
        attempt += 1
        out_w, out_h, kb = _render_once(svg_path, png_path, cur_w, browser, pal_ref)
        print(f"[PNG] Attempt {attempt}: {png_path} ({out_w}x{out_h}px, 16-color indexed, {kb:.1f} KB)")
        if not max_kb or kb <= max_kb or cur_w <= min_width:
            break
        # Scale width by sqrt(target_kb / actual_kb) * 0.97 so area reduction converges in 1-2 passes
        scaled_w = int(cur_w * math.sqrt(max_kb / kb) * 0.97)
        cur_w = max(min_width, min(scaled_w, cur_w - 80))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Convert an SVG into a crisp 16-color indexed PNG under a target KB size.")
    ap.add_argument("input_svg", help="Input SVG file path")
    ap.add_argument("output_png", nargs="?", default="", help="Output PNG file path")
    ap.add_argument("width_px", nargs="?", type=int, default=3400, help="Starting width in pixels (default: 3400)")
    ap.add_argument("colors", nargs="?", type=int, default=16, help="Palette size (default: 16)")
    ap.add_argument("--max-kb", type=float, default=100.0, help="Maximum allowed PNG size in KB (default: 100.0; 0 to disable)")
    args = ap.parse_args()

    out_png = args.output_png or (os.path.splitext(args.input_svg)[0] + ".png")
    svg_to_16color_png(args.input_svg, out_png, width_px=args.width_px, colors=args.colors, max_kb=args.max_kb)