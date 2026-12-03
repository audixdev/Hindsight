# SPDX-License-Identifier: GPL-3.0-or-later
"""Find the brand assets (assets/brand in a checkout, share/hindsight/brand when installed)."""

from __future__ import annotations

import os
import re
from functools import cache
from pathlib import Path

ENV_VAR = "HINDSIGHT_BRAND_DIR"


class MissingAssets(FileNotFoundError):
    pass


def _candidates() -> list[Path]:
    found = []
    if os.environ.get(ENV_VAR):
        found.append(Path(os.environ[ENV_VAR]))
    here = Path(__file__).resolve()
    found.append(here.parents[2] / "assets" / "brand")  # src/hindsight/ in a checkout
    # Installed: <prefix>/lib/python3.X/site-packages/hindsight/ -> <prefix>/share/hindsight/brand
    found += [parent / "share" / "hindsight" / "brand" for parent in here.parents]
    return found


@cache
def brand_dir() -> Path:
    for candidate in _candidates():
        if (candidate / "tokens.json").is_file():
            return candidate
    raise MissingAssets(
        "Hindsight's icons weren't found. Reinstall Hindsight, or set "
        f"{ENV_VAR} to the assets/brand folder."
    )


def tray_svg(state: str) -> Path:
    return brand_dir() / "svg" / "tray" / f"hindsight-tray-{state}.svg"


def app_icon_png(size: int = 64) -> Path:
    return brand_dir() / "png" / "app-icon" / "hicolor" / f"{size}x{size}" / "apps" / "hindsight.png"


def kdeglobals_path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kdeglobals"


def kde_text_color(path: Path | None = None) -> str | None:
    """Plasma's window text colour (`[Colors:Window] ForegroundNormal`) as #rrggbb.

    Plasma panels use the Window colours. Reading kdeglobals directly also works
    when Qt can't load KDE's platform theme (for example in the Nix dev shell),
    where QPalette would fall back to Qt's light default.
    """
    try:
        text = (path or kdeglobals_path()).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    section = ""
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("["):
            section = line
        elif section == "[Colors:Window]" and line.startswith("ForegroundNormal="):
            parts = line.split("=", 1)[1].split(",")
            try:
                r, g, b = (int(p) for p in parts[:3])
            except ValueError:
                return None
            return f"#{r:02x}{g:02x}{b:02x}"
    return None


_SCHEME_TEXT = re.compile(r"(\.ColorScheme-Text\s*\{\s*color\s*:\s*)#[0-9A-Fa-f]{3,8}")


def recolor_symbolic(svg: str, color: str) -> str:
    """Set the colour of a KDE symbolic icon (its `.ColorScheme-Text` class).

    Plasma recolours symbolic icons it loads from an icon theme, but Qt hands
    tray icons over as pixels, so Hindsight has to apply the colour itself.
    """
    return _SCHEME_TEXT.sub(lambda m: m.group(1) + color, svg)
