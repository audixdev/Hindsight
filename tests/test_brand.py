# SPDX-License-Identifier: GPL-3.0-or-later
"""The UI depends on these brand files; fail early if one goes missing."""

import json
from pathlib import Path

BRAND = Path(__file__).resolve().parent.parent / "assets" / "brand"


def test_tokens_have_brand_colours():
    tokens = json.loads((BRAND / "tokens.json").read_text())
    colours = {t["name"]: t["value"] for t in tokens["color"]["tokens"]}
    assert colours["bg"]["dark"] == "#0B0C0F"
    assert colours["accent"]["dark"] == "#FFB020"
    assert colours["rec"]["dark"] == "#FF4D5E"


def test_font_files_exist():
    tokens = json.loads((BRAND / "tokens.json").read_text())
    for font in tokens["type"]["fonts"]:
        assert (BRAND / font["file"]).is_file(), font["file"]


def test_tray_icons_exist():
    for state in ("idle", "active", "saving", "error", "paused"):
        assert (BRAND / "svg" / "tray" / f"hindsight-tray-{state}.svg").is_file()
