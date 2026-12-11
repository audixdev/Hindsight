"""Hindsight brand asset generator. Run: python3 brand.py <outdir>"""
import os
import sys
from glyphs import text_path, font

SG = os.path.expanduser("~/fonts/SpaceGrotesk%5Bwght%5D.ttf")
JB = os.path.expanduser("~/fonts/JetBrainsMono%5Bwght%5D.ttf")

# ---------- tokens ----------
INK = {
    "950": "#0B0C0F", "900": "#121318", "800": "#1A1C23", "700": "#252832",
    "600": "#363A47", "500": "#4C5160", "400": "#6B7080", "300": "#9AA0AE",
    "200": "#C4C8D2", "100": "#E6E8EE", "50": "#F5F6F8",
}
AMBER = {
    "300": "#FFD47A", "400": "#FFC24D", "500": "#FFB020", "600": "#E89500",
    "700": "#B87200", "800": "#7A4B00",
}
REC = "#FF4D5E"

OUT = sys.argv[1] if len(sys.argv) > 1 else "out"
SVG = os.path.join(OUT, "svg")


def save(rel, svg):
    p = os.path.join(SVG, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(svg.strip() + "\n")


# ---------- the mark: an eye whose pupil is a rewind symbol ----------
def eye_d(cx, cy, w, h):
    """Almond eye outline centred on cx,cy. h is the visual opening height."""
    x0, x1 = cx - w / 2, cx + w / 2
    # cubic midpoint y = 0.25*cy + 0.75*cp  -> solve control y for desired half-height
    cp = (h / 2) / 0.75
    return (f"M{x0:.2f} {cy:.2f} C{cx - w*0.32:.2f} {cy - cp:.2f} {cx + w*0.32:.2f} {cy - cp:.2f} {x1:.2f} {cy:.2f} "
            f"C{cx + w*0.32:.2f} {cy + cp:.2f} {cx - w*0.32:.2f} {cy + cp:.2f} {x0:.2f} {cy:.2f}Z")


def circle_d(cx, cy, r):
    return f"M{cx - r:.2f} {cy:.2f}a{r:.2f} {r:.2f} 0 1 0 {2*r:.2f} 0a{r:.2f} {r:.2f} 0 1 0 {-2*r:.2f} 0Z"


def rewind_d(cx, cy, r):
    """Two left-pointing triangles (⏪) sized to a pupil of radius r, optically centred."""
    th = r * 0.85          # triangle height (vertical)
    tw = r * 0.62          # triangle width
    off = -r * 0.07        # optical shift left (mass sits on the flat side)
    left = cx - tw + off
    mid = cx + off
    right = cx + tw + off
    t1 = f"M{left:.2f} {cy:.2f}L{mid:.2f} {cy - th/2:.2f}L{mid:.2f} {cy + th/2:.2f}Z"
    t2 = f"M{mid:.2f} {cy:.2f}L{right:.2f} {cy - th/2:.2f}L{right:.2f} {cy + th/2:.2f}Z"
    return t1 + t2


def rewind_only_d(cx, cy, th, tw):
    """Bare ⏪ used as the pupil itself at small sizes (no circle)."""
    off = -tw * 0.12
    l, m, r = cx - tw + off, cx + off, cx + tw + off
    return (f"M{l:.2f} {cy:.2f}L{m:.2f} {cy - th/2:.2f}L{m:.2f} {cy + th/2:.2f}Z"
            f"M{m:.2f} {cy:.2f}L{r:.2f} {cy - th/2:.2f}L{r:.2f} {cy + th/2:.2f}Z")


def mark_parts(size=256, small=False):
    c = size / 2
    if small:   # optical small size (16–32 px): heavier lid, the ⏪ IS the pupil
        w, h, sw = size * 0.88, size * 0.52, size * 0.10
        return eye_d(c, c, w, h), sw, rewind_only_d(c, c, h * 0.60, h * 0.36)
    w, h, sw, r = size * 0.84, size * 0.46, size * 0.07, size * 0.155
    return eye_d(c, c, w, h), sw, circle_d(c, c, r) + rewind_d(c, c, r)


def mark_group(size=256, lid="#FFB020", pupil="#FFB020", small=False, extra=""):
    eye, sw, pup = mark_parts(size, small)
    return (f'<g {extra}><path d="{eye}" fill="none" stroke="{lid}" stroke-width="{sw:.2f}" stroke-linejoin="round"/>'
            f'<path d="{pup}" fill="{pupil}" fill-rule="evenodd"/></g>')


def mark_svg(lid, pupil, small=False, size=256, bg=None):
    bgr = f'<rect width="{size}" height="{size}" fill="{bg}"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size}" height="{size}">'
            f'{bgr}{mark_group(size, lid, pupil, small)}</svg>')


# ---------- wordmark: Space Grotesk Bold, amber tittles on both i's ----------
WM_SIZE = 200
WM_WGHT = 700
WM_TRACK = -4


def wordmark_parts(x=0, baseline=0, size=WM_SIZE, ink="#F5F6F8", dot="#FFB020"):
    """Returns (svg_fragment, width, cap_top, baseline) for 'Hindsight' with dotless i + round dots."""
    word = "Hındsight".replace("i", "ı")
    track = WM_TRACK * size / WM_SIZE
    d, width, info = text_path(SG, WM_WGHT, word, size, x, baseline, tracking=track)
    f = font(SG, WM_WGHT)
    gs = f.getGlyphSet()
    cmap = f.getBestCmap()
    from fontTools.pens.boundsPen import BoundsPen
    bi = BoundsPen(gs); gs[cmap[ord("i")]].draw(bi)
    bd = BoundsPen(gs); gs[cmap[0x131]].draw(bd)
    bh = BoundsPen(gs); gs[cmap[ord("H")]].draw(bh)
    s = size / f["head"].unitsPerEm
    i_top, stem_top = bi.bounds[3], bd.bounds[3]
    dot_h = (i_top - stem_top) * 0.62          # visible dot height in the font
    dot_cy_u = i_top - dot_h / 2
    stem_w = (bd.bounds[2] - bd.bounds[0])
    r = max(stem_w * 0.62, dot_h * 0.55) * s
    dots = ""
    for ch, gx, b, _ in info:
        if ch == "ı":
            cx = gx + (b[0] + b[2]) / 2 * s
            cy = baseline - dot_cy_u * s
            dots += f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{dot}"/>'
    frag = f'<path d="{d}" fill="{ink}"/>{dots}'
    cap_top = baseline - bh.bounds[3] * s
    asc_top = baseline - i_top * s - (r - dot_h / 2 * s)
    return frag, width, cap_top, asc_top, baseline + 0.23 * size  # rough descender for g


def wordmark_svg(ink, dot, pad=8):
    frag, w, cap, top, desc = wordmark_parts(0, 0, ink=ink, dot=dot)
    y0 = min(cap, top) - pad
    H = desc - y0 + pad
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{-pad} {y0:.2f} {w + 2*pad:.2f} {H:.2f}" '
            f'width="{w + 2*pad:.0f}" height="{H:.0f}">{frag}</svg>')


# ---------- lockups ----------
def lockup_h(lid, pupil, ink, dot, bg=None, pad=40):
    m = 256
    size = 132
    gap = 34
    # align the wordmark's cap height to the eye opening, baseline at eye centre + cap/2
    f = font(SG, WM_WGHT)
    capH = f["OS/2"].sCapHeight * size / f["head"].unitsPerEm
    baseline = m / 2 + capH / 2
    frag, w, cap, top, desc = wordmark_parts(m + gap, baseline, size=size, ink=ink, dot=dot)
    W = m + gap + w + 24
    H = m
    bgr = f'<rect width="{W:.2f}" height="{H}" fill="{bg}"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.2f} {H}" '
            f'width="{W:.0f}" height="{H}">{bgr}{mark_group(m, lid, pupil)}{frag}</svg>')


def lockup_v(lid, pupil, ink, dot, bg=None):
    size = 120
    frag, w, cap, top, desc = wordmark_parts(0, 0, size=size, ink=ink, dot=dot)
    m = 256
    W = max(w, m) + 80
    mx = (W - m) / 2
    tx = (W - w) / 2
    base = m + 10 - cap * 1.0   # cap is negative (above baseline)
    frag, w, cap, top, desc = wordmark_parts(tx, base - 10, size=size, ink=ink, dot=dot)
    H = desc + 30
    bgr = f'<rect width="{W:.2f}" height="{H:.2f}" fill="{bg}"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 10 {W:.2f} {H - 10:.2f}" width="{W:.0f}" height="{H - 10:.0f}">'
            f'{bgr}<g transform="translate({mx:.2f},0)">{mark_group(m, lid, pupil)}</g>{frag}</svg>')


# ---------- app icon ----------
def app_icon(small=False):
    S = 512
    pad = 16 if not small else 4
    r = 116
    inner = S - 2 * pad
    msz = 380 if not small else 470
    mo = (S - msz) / 2
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {S} {S}" width="{S}" height="{S}">
<defs>
 <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="{INK['800']}"/><stop offset="1" stop-color="{INK['950']}"/>
 </linearGradient>
 <radialGradient id="halo" cx="0.5" cy="0.5" r="0.5">
  <stop offset="0" stop-color="{AMBER['500']}" stop-opacity="0.22"/>
  <stop offset="1" stop-color="{AMBER['500']}" stop-opacity="0"/>
 </radialGradient>
 <filter id="glow" x="-30%" y="-30%" width="160%" height="160%">
  <feGaussianBlur stdDeviation="{10 if not small else 6}" result="b"/>
  <feColorMatrix in="b" type="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 0.75 0"/>
  <feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge>
 </filter>
 <clipPath id="sq"><rect x="{pad}" y="{pad}" width="{inner}" height="{inner}" rx="{r}"/></clipPath>
</defs>
<rect x="{pad}" y="{pad}" width="{inner}" height="{inner}" rx="{r}" fill="url(#bg)"/>
<g clip-path="url(#sq)"><ellipse cx="256" cy="262" rx="230" ry="170" fill="url(#halo)"/></g>
<rect x="{pad + 1}" y="{pad + 1}" width="{inner - 2}" height="{inner - 2}" rx="{r - 1}" fill="none" stroke="#FFFFFF" stroke-opacity="0.07" stroke-width="2"/>
<g transform="translate({mo},{mo})" filter="url(#glow)">{mark_group(msz, AMBER['500'], AMBER['500'], small)}</g>
</svg>'''


# ---------- tray (KDE/StatusNotifier) symbolic icons, 22px grid ----------
TRAY_STYLE = '<style id="current-color-scheme" type="text/css">.ColorScheme-Text{color:#232629;}</style>'


def tray(name, body, desc):
    return name, (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 22 22" width="22" height="22">'
                  f'<title>{desc}</title>{TRAY_STYLE}{body}</svg>')


def tray_set():
    eye = eye_d(11, 11, 19, 11.5)
    pup = rewind_only_d(11, 11, 7.2, 4.0)
    pup_ring = circle_d(11, 11, 3.6)
    base = f'<path class="ColorScheme-Text" d="{eye}" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>'
    items = [
        tray("hindsight-tray-idle", base +
             f'<path class="ColorScheme-Text" d="{pup_ring}" fill="none" stroke="currentColor" stroke-width="1.5"/>',
             "Hindsight – replay buffer off"),
        tray("hindsight-tray-active", base +
             f'<path class="ColorScheme-Text" d="{pup}" fill="currentColor" fill-rule="evenodd"/>',
             "Hindsight – replay buffer running"),
        tray("hindsight-tray-active-accent",
             f'<path d="{eye}" fill="none" stroke="{AMBER["500"]}" stroke-width="1.6" stroke-linejoin="round"/>'
             f'<path d="{pup}" fill="{AMBER["500"]}" fill-rule="evenodd"/>',
             "Hindsight – replay buffer running (accent)"),
        tray("hindsight-tray-saving", base +
             f'<path d="{pup}" fill="{AMBER["500"]}" fill-rule="evenodd"/>'
             f'<circle cx="17.5" cy="4.5" r="4.2" fill="{AMBER["500"]}"/>'
             f'<path d="M17.5 2.2v3.8M15.8 4.5l1.7 1.7 1.7-1.7" stroke="#0B0C0F" stroke-width="1.3" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
             "Hindsight – saving clip"),
        tray("hindsight-tray-recording", base +
             f'<path class="ColorScheme-Text" d="{pup}" fill="currentColor" fill-rule="evenodd"/>'
             f'<circle cx="18" cy="4" r="3" fill="{REC}"/>',
             "Hindsight – manual recording"),
        tray("hindsight-tray-paused",
             f'<mask id="m"><rect width="22" height="22" fill="#fff"/><path d="M3 2L20 20" stroke="#000" stroke-width="4"/></mask>'
             f'<g mask="url(#m)">{base}<path class="ColorScheme-Text" d="{pup_ring}" fill="none" stroke="currentColor" stroke-width="1.5"/></g>'
             f'<path class="ColorScheme-Text" d="M3.5 2.5L19.5 19.5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>',
             "Hindsight – paused / disabled"),
        tray("hindsight-tray-error", base +
             f'<path class="ColorScheme-Text" d="{pup_ring}" fill="none" stroke="currentColor" stroke-width="1.5"/>'
             f'<circle cx="17.5" cy="4.5" r="4.2" fill="{REC}"/><path d="M17.5 2.4v2.6M17.5 6.6v.01" stroke="#fff" stroke-width="1.5" stroke-linecap="round"/>',
             "Hindsight – error"),
    ]
    return items


# ---------- UI icon set, 24px, 1.75 stroke, round caps ----------
def ui(name, body):
    return name, (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" fill="none" '
                  f'stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')


# Five-point star, outer radius 9.2, inner 4.1, centred a little low so it sits optically centred.
STAR_D = ("M12 3.4L14.41 9.28L20.75 9.76L15.9 13.87L17.41 20.04L12 16.7"
          "L6.59 20.04L8.1 13.87L3.25 9.76L9.59 9.28z")


def ui_set():
    return [
        ui("clip-save", '<path d="M4 7a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="M12 8.5v6M9.5 12l2.5 2.5 2.5-2.5"/>'),
        ui("replay-buffer", '<path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1"/><path d="M3.5 4.5v4h4"/><path d="M13.5 9.5l-3 2.5 3 2.5zM16.5 9.5l-3 2.5 3 2.5z" fill="currentColor" stroke-width="1.2"/>'),
        ui("record", '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3.5" fill="currentColor" stroke="none"/>'),
        ui("trim", '<path d="M8 5H5.5v14H8M16 5h2.5v14H16"/><rect x="9.5" y="9" width="5" height="6" rx="1" fill="currentColor" stroke="none"/>'),
        ui("library", '<rect x="3" y="4" width="7.5" height="7" rx="1.5"/><rect x="13.5" y="4" width="7.5" height="7" rx="1.5"/><rect x="3" y="14" width="7.5" height="6" rx="1.5"/><rect x="13.5" y="14" width="7.5" height="6" rx="1.5"/>'),
        ui("play", '<path d="M7 4.8v14.4a.8.8 0 0 0 1.2.7l11.4-7.2a.8.8 0 0 0 0-1.4L8.2 4.1A.8.8 0 0 0 7 4.8z"/>'),
        ui("pause", '<rect x="6.25" y="4.5" width="3.75" height="15" rx="1"/><rect x="14" y="4.5" width="3.75" height="15" rx="1"/>'),
        ui("back", '<path d="M19.5 12h-15M10.5 6l-6 6 6 6"/>'),
        ui("volume", '<path d="M3.5 9.6v4.8a1 1 0 0 0 1 1h3.1l4.6 3.9a.6.6 0 0 0 1-.46V5.16a.6.6 0 0 0-1-.46L7.6 8.6H4.5a1 1 0 0 0-1 1z"/><path d="M16.5 9a4.2 4.2 0 0 1 0 6M19.2 6.5a7.8 7.8 0 0 1 0 11"/>'),
        ui("volume-muted", '<path d="M3.5 9.6v4.8a1 1 0 0 0 1 1h3.1l4.6 3.9a.6.6 0 0 0 1-.46V5.16a.6.6 0 0 0-1-.46L7.6 8.6H4.5a1 1 0 0 0-1 1z"/><path d="M16.5 9.5l5 5M21.5 9.5l-5 5"/>'),
        ui("share", '<path d="M12 15V3.5M7.5 8 12 3.5 16.5 8"/><path d="M5 12.5V19a1.5 1.5 0 0 0 1.5 1.5h11A1.5 1.5 0 0 0 19 19v-6.5"/>'),
        ui("folder", '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'),
        ui("hotkey", '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6.5 10h.01M10 10h.01M13.5 10h.01M17.5 10h.01M8 14h8"/>'),
        ui("microphone", '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>'),
        ui("settings", '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>'),
        ui("delete", '<path d="M4 6.5h16M9.5 6.5V4.5h5v2M6 6.5l1 13h10l1-13"/><path d="M10 10.5v5.5M14 10.5v5.5"/>'),
        ui("timeline", '<path d="M3 17h18M3 13.5v7M21 13.5v7"/><path d="M12 8v12"/><path d="M9.5 4h5L12 7.5z" fill="currentColor"/>'),
        ui("monitor", '<rect x="2.5" y="4" width="19" height="13" rx="2"/><path d="M8.5 21h7M12 17v4"/>'),
        ui("gamepad", '<path d="M7.5 7h9a5 5 0 0 1 4.8 6.3l-.9 3.4a2.4 2.4 0 0 1-4 1.1L14.5 16h-5l-1.9 1.8a2.4 2.4 0 0 1-4-1.1l-.9-3.4A5 5 0 0 1 7.5 7z"/><path d="M8 10v4M6 12h4M15.5 11h.01M17.5 13h.01"/>'),
        ui("star", '<path d="' + STAR_D + '"/>'),
        ui("star-filled", '<path d="' + STAR_D + '" fill="currentColor"/>'),
        ui("search", '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.3 15.3l5.2 5.2"/>'),
        ui("hindsight", '<path d="' + eye_d(12, 12, 20, 11.5) + '"/><path d="' + circle_d(12, 12, 4) + rewind_d(12, 12, 4) + '" fill="currentColor" stroke="none" fill-rule="evenodd"/>'),
    ]


# ---------- GitHub assets ----------
def social_preview():
    W, H = 1280, 640
    m = 300
    size = 150
    f = font(SG, WM_WGHT)
    capH = f["OS/2"].sCapHeight * size / f["head"].unitsPerEm
    _, w, *_ = wordmark_parts(0, 0, size=size)
    total = m + 40 + w
    x0 = (W - total) / 2
    baseline = 300 + capH / 2
    frag, *_ = wordmark_parts(x0 + m + 40, baseline, size=size)
    tag_d, tw, _ = text_path(JB, 500, "INSTANT REPLAY CLIPPING FOR LINUX", 26, 0, 0, tracking=4)
    tx = (W - tw) / 2
    tag_d, _, _ = text_path(JB, 500, "INSTANT REPLAY CLIPPING FOR LINUX", 26, tx, 520, tracking=4)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
<defs>
 <radialGradient id="g" cx="0.5" cy="0.47" r="0.6"><stop offset="0" stop-color="{AMBER['500']}" stop-opacity="0.16"/><stop offset="1" stop-color="{AMBER['500']}" stop-opacity="0"/></radialGradient>
 <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="#FFFFFF" stroke-opacity="0.035"/></pattern>
 <filter id="glow" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="8" result="b"/><feColorMatrix in="b" type="matrix" values="1 0 0 0 0 0 1 0 0 0 0 0 1 0 0 0 0 0 .7 0"/><feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge></filter>
</defs>
<rect width="{W}" height="{H}" fill="{INK['950']}"/>
<rect width="{W}" height="{H}" fill="url(#grid)"/>
<rect width="{W}" height="{H}" fill="url(#g)"/>
<g transform="translate({x0:.2f},{300 - m/2})" filter="url(#glow)">{mark_group(m, AMBER['500'], AMBER['500'])}</g>
{frag}
<path d="{tag_d}" fill="{INK['300']}"/>
{timeline_strip(W, 588)}
</svg>'''


def timeline_strip(W, y):
    """Decorative scrub-bar: tick marks with an amber 'saved' segment — the last 30 s."""
    out = []
    for i, x in enumerate(range(80, W - 79, 12)):
        h = 14 if i % 5 == 0 else 7
        out.append(f'<rect x="{x}" y="{y - h/2}" width="2" height="{h}" fill="#FFFFFF" fill-opacity="0.12"/>')
    sx, ex = W - 80 - 300, W - 80
    out.append(f'<rect x="{sx}" y="{y - 3}" width="{ex - sx}" height="6" rx="3" fill="{AMBER["500"]}"/>')
    out.append(f'<rect x="{sx - 2}" y="{y - 14}" width="4" height="28" rx="2" fill="{AMBER["300"]}"/>')
    out.append(f'<rect x="{ex - 2}" y="{y - 14}" width="4" height="28" rx="2" fill="{AMBER["300"]}"/>')
    return "".join(out)


def readme_banner():
    W, H = 1600, 400
    m = 220
    size = 120
    f = font(SG, WM_WGHT)
    capH = f["OS/2"].sCapHeight * size / f["head"].unitsPerEm
    _, w, *_ = wordmark_parts(0, 0, size=size)
    x0 = (W - (m + 32 + w)) / 2
    baseline = 180 + capH / 2
    frag, *_ = wordmark_parts(x0 + m + 32, baseline, size=size)
    t = "Save the play you just made."
    _, tw, _ = text_path(SG, 500, t, 34, 0, 0)
    td, _, _ = text_path(SG, 500, t, 34, (W - tw) / 2, 320)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
<defs><radialGradient id="g" cx="0.5" cy="0.45" r="0.55"><stop offset="0" stop-color="{AMBER['500']}" stop-opacity="0.15"/><stop offset="1" stop-color="{AMBER['500']}" stop-opacity="0"/></radialGradient>
<pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="#FFFFFF" stroke-opacity="0.035"/></pattern></defs>
<rect width="{W}" height="{H}" rx="24" fill="{INK['950']}"/>
<rect width="{W}" height="{H}" rx="24" fill="url(#grid)"/>
<rect width="{W}" height="{H}" rx="24" fill="url(#g)"/>
<g transform="translate({x0:.2f},{180 - m/2})">{mark_group(m, AMBER['500'], AMBER['500'])}</g>
{frag}
<path d="{td}" fill="{INK['300']}"/>
</svg>'''


def main():
    A5, I50, I950 = AMBER["500"], INK["50"], INK["950"]
    # marks
    save("mark/hindsight-mark.svg", mark_svg(A5, A5))
    save("mark/hindsight-mark-small.svg", mark_svg(A5, A5, small=True))
    save("mark/hindsight-mark-light.svg", mark_svg(I950, A5.replace(A5, AMBER["600"])))
    save("mark/hindsight-mark-mono-white.svg", mark_svg("#FFFFFF", "#FFFFFF"))
    save("mark/hindsight-mark-mono-black.svg", mark_svg("#000000", "#000000"))
    # wordmarks
    save("wordmark/hindsight-wordmark-dark-bg.svg", wordmark_svg(I50, A5))
    save("wordmark/hindsight-wordmark-light-bg.svg", wordmark_svg(I950, AMBER["600"]))
    save("wordmark/hindsight-wordmark-mono-white.svg", wordmark_svg("#FFFFFF", "#FFFFFF"))
    save("wordmark/hindsight-wordmark-mono-black.svg", wordmark_svg("#000000", "#000000"))
    # lockups
    save("lockup/hindsight-horizontal-dark-bg.svg", lockup_h(A5, A5, I50, A5))
    save("lockup/hindsight-horizontal-light-bg.svg", lockup_h(I950, AMBER["600"], I950, AMBER["600"]))
    save("lockup/hindsight-horizontal-mono-white.svg", lockup_h("#FFF", "#FFF", "#FFF", "#FFF"))
    save("lockup/hindsight-horizontal-mono-black.svg", lockup_h("#000", "#000", "#000", "#000"))
    save("lockup/hindsight-stacked-dark-bg.svg", lockup_v(A5, A5, I50, A5))
    save("lockup/hindsight-stacked-light-bg.svg", lockup_v(I950, AMBER["600"], I950, AMBER["600"]))
    # app icon
    save("app-icon/hindsight.svg", app_icon())
    save("app-icon/hindsight-small.svg", app_icon(small=True))
    # tray + ui
    for n, s in tray_set():
        save(f"tray/{n}.svg", s)
    for n, s in ui_set():
        save(f"ui/{n}.svg", s)
    # github
    save("github/social-preview.svg", social_preview())
    save("github/readme-banner.svg", readme_banner())


if __name__ == "__main__":
    main()
