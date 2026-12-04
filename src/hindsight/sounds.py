# SPDX-License-Identifier: GPL-3.0-or-later
"""The sound played when a clip is saved, or fails to save.

QSoundEffect plays on Qt Multimedia's own audio thread: play() returns at
once, so a sound never holds up saving or recording. The sounds are loaded at
startup so the first one plays without a delay.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QUrl

from hindsight.resources import MissingAssets, brand_dir

log = logging.getLogger(__name__)

SAVED = "clip-saved"
FAILED = "clip-failed"


def effect_volume(percent: int) -> float:
    """Slider percent -> QSoundEffect volume (linear gain). Squared, so the
    slider feels even: 50 % sounds about half as loud, not barely quieter."""
    p = max(0, min(100, percent)) / 100
    return p * p


def sound_url(name: str) -> QUrl | None:
    try:
        path = brand_dir() / "sounds" / f"{name}.wav"
    except MissingAssets:
        return None
    return QUrl.fromLocalFile(str(path)) if path.is_file() else None


def _qt_effect(parent: QObject):
    from PySide6.QtMultimedia import QSoundEffect

    return QSoundEffect(parent)


class SaveSounds(QObject):
    def __init__(
        self,
        *,
        enabled: bool = True,
        volume: int = 60,
        make_effect: Callable[[QObject], object] = _qt_effect,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._enabled = enabled
        self._volume = volume
        self._effects: dict[str, object] = {}
        self._warned = False
        for name in (SAVED, FAILED):
            url = sound_url(name)
            if url is None:
                log.warning("Sound %s.wav is missing; it won't play.", name)
                continue
            try:
                effect = make_effect(self)
            except Exception as e:  # noqa: BLE001 (Qt Multimedia unavailable)
                log.warning("Sounds are off: Qt Multimedia couldn't be loaded (%s).", e)
                break
            effect.setSource(url)
            effect.setVolume(effect_volume(volume))
            self._effects[name] = effect

    @property
    def enabled(self) -> bool:
        return self._enabled

    def configure(self, enabled: bool, volume: int) -> None:
        self._enabled, self._volume = enabled, volume
        for effect in self._effects.values():
            effect.setVolume(effect_volume(volume))

    def saved(self) -> None:
        if self._enabled:
            self._play(SAVED, self._volume)

    def failed(self) -> None:
        if self._enabled:
            self._play(FAILED, self._volume)

    def preview(self, volume: int) -> None:
        """Play the saved sound at this volume, even when sounds are off (Settings' Test)."""
        self._play(SAVED, volume)

    def _play(self, name: str, volume: int) -> None:
        effect = self._effects.get(name)
        if effect is None:
            return
        if hasattr(effect, "status"):
            from PySide6.QtMultimedia import QSoundEffect

            if effect.status() == QSoundEffect.Status.Error:
                if not self._warned:
                    log.warning("Can't play sounds: no audio output, or the sound file couldn't be read.")
                    self._warned = True
                return
        effect.setVolume(effect_volume(volume))
        effect.stop()  # restart if the previous one is still playing
        effect.play()
