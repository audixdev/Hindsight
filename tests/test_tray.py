# SPDX-License-Identifier: GPL-3.0-or-later
import pytest

from hindsight.recorder import State
from hindsight.resources import brand_dir, kde_text_color, recolor_symbolic, tray_svg
from hindsight.tray import ICON_SIZES, render_icon, tray_view


def view(state, flashing=False, hotkey="F8", error=""):
    return tray_view(state, flashing=flashing, buffer_seconds=30, hotkey=hotkey, error=error)


def test_brand_dir_found():
    assert (brand_dir() / "tokens.json").is_file()


@pytest.mark.parametrize("state", list(State))
def test_every_state_has_an_icon(state):
    for flashing in (False, True):
        assert tray_svg(view(state, flashing).icon).is_file()


def test_running():
    v = view(State.RUNNING)
    assert v.icon == "active"
    assert v.status == "Buffer running · 30 s"
    assert "Press F8 to save a clip." in v.tooltip
    assert v.can_save and not v.can_retry


def test_running_without_hotkey():
    assert "hindsight save" in view(State.RUNNING, hotkey="").tooltip


def test_saved_flash_uses_saving_icon():
    assert view(State.RUNNING, flashing=True).icon == "saving"
    assert view(State.SAVING).icon == "saving"
    assert not view(State.SAVING).can_save


def test_error_offers_retry():
    v = view(State.ERROR, error="gpu-screen-recorder isn't installed.")
    assert v.icon == "error" and v.can_retry and not v.can_save
    assert v.tooltip == "gpu-screen-recorder isn't installed."


def test_starting_and_stopped_are_idle():
    assert view(State.STARTING).icon == "idle"
    assert view(State.STOPPED).icon == "idle"


def test_recolor_symbolic():
    svg = '<style>.ColorScheme-Text{color:#232629;}</style><path class="ColorScheme-Text"/>'
    assert recolor_symbolic(svg, "#fcfcfc") == (
        '<style>.ColorScheme-Text{color:#fcfcfc;}</style><path class="ColorScheme-Text"/>'
    )


def test_render_icon_uses_the_colour(qapp):
    svg = tray_svg("active").read_text()
    icon = render_icon(svg, "#ff0000")
    image = icon.pixmap(22, 22).toImage()
    colours = {
        (image.pixelColor(x, y).red(), image.pixelColor(x, y).green())
        for x in range(22)
        for y in range(22)
        if image.pixelColor(x, y).alpha() > 200
    }
    assert colours, "icon rendered empty"
    assert all(r > 200 and g < 60 for r, g in colours), colours
    assert sorted(s.width() for s in icon.availableSizes()) == sorted(ICON_SIZES)


def test_saving_icon_keeps_brand_amber(qapp):
    # The amber pupil and badge are fixed colours, not ColorScheme-Text.
    image = render_icon(tray_svg("saving").read_text(), "#ffffff").pixmap(44, 44).toImage()
    amber = [
        1
        for x in range(44)
        for y in range(44)
        if (c := image.pixelColor(x, y)).alpha() > 200 and c.red() > 240 and 150 < c.green() < 200 and c.blue() < 80
    ]
    assert amber


def test_kde_text_color(tmp_path):
    f = tmp_path / "kdeglobals"
    # Excerpt from the dev machine (Breeze Dark): Header comes before Window.
    f.write_text(
        "[Colors:Header]\nForegroundNormal=1,2,3\n\n"
        "[Colors:Window]\nBackgroundNormal=32,35,38\nForegroundNormal=252,252,252\n"
    )
    assert kde_text_color(f) == "#fcfcfc"
    f.write_text("[General]\nColorScheme=Foo\n")
    assert kde_text_color(f) is None
    assert kde_text_color(tmp_path / "missing") is None


def test_menu_shows_the_version(qapp):
    from hindsight import __version__
    from hindsight.tray import Tray

    tray = Tray()
    assert f"Hindsight {__version__}" in [a.text() for a in tray._menu.actions()]


def test_paused_waiting_and_unfocused(qapp):
    from hindsight.tray import Tray

    args = dict(flashing=False, buffer_seconds=30, hotkey="F8", error="")
    paused = tray_view(State.STOPPED, paused=True, **args)
    assert paused.icon == "paused" and paused.paused and not paused.can_save
    assert tray_view(State.STOPPED, waiting=True, **args).status == "Waiting for a game"
    assert tray_view(State.STOPPED, waiting=True, problem="No KWin.", **args).icon == "error"
    away = tray_view(State.RUNNING, unfocused=True, **args)
    assert away.status == "Game not in focus" and away.can_save

    tray = Tray()
    toggled = []
    tray.pauseToggled.connect(toggled.append)
    tray.update(paused)
    assert tray._pause.isChecked() and toggled == []
    tray._pause.trigger()
    assert toggled == [False]
