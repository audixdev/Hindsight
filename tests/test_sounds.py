# SPDX-License-Identifier: GPL-3.0-or-later
import math
import struct
import wave

import pytest

from hindsight.resources import brand_dir
from hindsight.sounds import FAILED, SAVED, SaveSounds, effect_volume


class FakeEffect:
    def __init__(self, _parent):
        self.source = None
        self.volume = None
        self.plays = 0

    def setSource(self, url):  # noqa: N802
        self.source = url

    def setVolume(self, v):  # noqa: N802
        self.volume = v

    def stop(self):
        pass

    def play(self):
        self.plays += 1


@pytest.fixture
def sounds(qapp):
    return SaveSounds(enabled=True, volume=60, make_effect=FakeEffect)


def test_effect_volume():
    assert effect_volume(0) == 0 and effect_volume(100) == 1
    assert effect_volume(50) == 0.25
    assert effect_volume(150) == 1 and effect_volume(-5) == 0


def test_saved_and_failed_play_different_sounds(sounds):
    sounds.saved()
    sounds.saved()
    sounds.failed()
    saved, failed = sounds._effects[SAVED], sounds._effects[FAILED]
    assert (saved.plays, failed.plays) == (2, 1)
    assert saved.source.toLocalFile().endswith("clip-saved.wav")
    assert failed.source.toLocalFile().endswith("clip-failed.wav")
    assert saved.volume == effect_volume(60)


def test_disabled_plays_nothing(sounds):
    sounds.configure(False, 60)
    sounds.saved()
    sounds.failed()
    assert sounds._effects[SAVED].plays == 0 and sounds._effects[FAILED].plays == 0


def test_volume_and_preview(sounds):
    sounds.configure(False, 20)
    sounds.preview(80)  # Test button works even when sounds are off
    assert sounds._effects[SAVED].plays == 1 and sounds._effects[SAVED].volume == effect_volume(80)
    sounds.configure(True, 20)
    sounds.saved()
    assert sounds._effects[SAVED].volume == effect_volume(20)


def test_missing_multimedia_is_not_fatal(qapp):
    def broken(_parent):
        raise ImportError("no QtMultimedia")

    s = SaveSounds(make_effect=broken)
    s.saved()  # nothing happens, nothing raised


@pytest.mark.parametrize("name, max_seconds, max_peak_db", [("clip-saved", 0.5, -10), ("clip-failed", 0.6, -12)])
def test_sound_files_are_short_and_quiet(name, max_seconds, max_peak_db):
    with wave.open(str(brand_dir() / "sounds" / f"{name}.wav")) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 48000)
        seconds = w.getnframes() / w.getframerate()
        frames = w.readframes(w.getnframes())
    samples = struct.unpack(f"<{len(frames) // 2}h", frames)
    peak_db = 20 * math.log10(max(abs(v) for v in samples) / 32767)
    assert 0.2 < seconds <= max_seconds
    assert peak_db <= max_peak_db
    assert abs(samples[-1]) < 50  # faded out, no click at the end


def test_real_qsoundeffect_loads(qapp, wait_until):
    from PySide6.QtMultimedia import QSoundEffect

    s = SaveSounds(enabled=True, volume=0)
    effect = s._effects[SAVED]
    assert wait_until(lambda: effect.status() != QSoundEffect.Status.Loading, timeout=5)
    # Ready where there's audio; Error in a build sandbox without any. Either way no crash.
    assert effect.status() in (QSoundEffect.Status.Ready, QSoundEffect.Status.Error)
