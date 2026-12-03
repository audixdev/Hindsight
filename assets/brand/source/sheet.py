"""Render PNGs from the SVGs and build a contact sheet for review."""
import os, subprocess, sys, glob

OUT = sys.argv[1]
SVG = os.path.join(OUT, "svg")
PNG = os.path.join(OUT, "png")


def r(src, dst, w=None, h=None):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    cmd = ["rsvg-convert", src, "-o", dst]
    if w: cmd += ["-w", str(w)]
    if h: cmd += ["-h", str(h)]
    subprocess.run(cmd, check=True)


# app icon: hicolor sizes (small variant for <=32)
for s in [16, 22, 24, 32, 48, 64, 128, 256, 512]:
    src = "hindsight-small.svg" if s <= 32 else "hindsight.svg"
    r(f"{SVG}/app-icon/{src}", f"{PNG}/app-icon/hicolor/{s}x{s}/apps/hindsight.png", s, s)
for f in glob.glob(f"{SVG}/mark/*.svg"):
    n = os.path.basename(f)[:-4]
    for s in [64, 256, 1024]:
        r(f, f"{PNG}/mark/{n}-{s}.png", s, s)
for d in ["wordmark", "lockup"]:
    for f in glob.glob(f"{SVG}/{d}/*.svg"):
        n = os.path.basename(f)[:-4]
        r(f, f"{PNG}/{d}/{n}.png", h=256 if d == "lockup" else 200)
        r(f, f"{PNG}/{d}/{n}@2x.png", h=512 if d == "lockup" else 400)
for f in glob.glob(f"{SVG}/tray/*.svg"):
    n = os.path.basename(f)[:-4]
    for s in [22, 44]:
        r(f, f"{PNG}/tray/{n}-{s}.png", s, s)
r(f"{SVG}/github/social-preview.svg", f"{PNG}/github/social-preview.png", 1280, 640)
r(f"{SVG}/github/readme-banner.svg", f"{PNG}/github/readme-banner.png", 1600, 400)
print("png ok")
