"""Turn text into SVG path data using a variable font instance (so the logo never depends on installed fonts)."""
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.boundsPen import BoundsPen

_cache = {}


def font(path, wght):
    key = (path, wght)
    if key not in _cache:
        f = TTFont(path)
        if "fvar" in f:
            f = instantiateVariableFont(f, {"wght": wght})
        _cache[key] = f
    return _cache[key]


def text_path(path, wght, text, size, x=0, y=0, tracking=0):
    """Return (svg_d, advance_width, per-glyph info). y is baseline."""
    f = font(path, wght)
    gs = f.getGlyphSet()
    cmap = f.getBestCmap()
    upm = f["head"].unitsPerEm
    s = size / upm
    pen = SVGPathPen(gs)
    cx = 0
    info = []
    for ch in text:
        gname = cmap[ord(ch)]
        g = gs[gname]
        tp = TransformPen(pen, (s, 0, 0, -s, x + cx, y))
        g.draw(tp)
        bp = BoundsPen(gs)
        g.draw(bp)
        info.append((ch, x + cx, bp.bounds, s))
        cx += g.width * s + tracking
    return pen.getCommands(), cx - tracking, info


def glyph_path(path, wght, ch, size, x, y):
    d, _, _ = text_path(path, wght, ch, size, x, y)
    return d
