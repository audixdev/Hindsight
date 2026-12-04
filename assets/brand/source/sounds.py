"""Hindsight's sounds, synthesised from scratch. Run: python3 sounds.py <outdir>

Written for Hindsight and dedicated to the public domain (CC0 1.0).
Standard library only, so the output is the same on every machine.

clip-saved.wav   two soft rising notes (A5 -> E6), a tape-deck "got it"
clip-failed.wav  two lower falling notes (E5 -> B4), quieter and duller
"""

import math
import os
import struct
import sys
import wave

RATE = 48000


def note(freq, start, length, gain, brightness=0.18, attack=0.004, decay=0.075):
    """A sine with a little second harmonic, quick attack and exponential decay."""
    samples = []
    for i in range(int(length * RATE)):
        t = i / RATE
        env = min(1.0, t / attack) * math.exp(-t / decay)
        wave_ = math.sin(2 * math.pi * freq * t) + brightness * math.sin(2 * math.pi * 2 * freq * t)
        samples.append(gain * env * wave_ / (1 + brightness))
    return start, samples


def mix(notes, total):
    out = [0.0] * int(total * RATE)
    for start, samples in notes:
        offset = int(start * RATE)
        for i, v in enumerate(samples):
            if offset + i < len(out):
                out[offset + i] += v
    # 3 ms fade out so the file never ends on a click
    fade = int(0.003 * RATE)
    for i in range(fade):
        out[-1 - i] *= i / fade
    return out


def write(path, samples):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, v)) * 32767)) for v in samples))


def db(value):
    return 10 ** (value / 20)


def clip_saved():
    return mix(
        [
            note(880.00, 0.000, 0.30, db(-15)),
            note(1318.51, 0.070, 0.33, db(-14)),
        ],
        total=0.40,
    )


def clip_failed():
    return mix(
        [
            note(659.25, 0.000, 0.30, db(-17), brightness=0.06, decay=0.09),
            note(493.88, 0.110, 0.36, db(-17), brightness=0.06, decay=0.11),
        ],
        total=0.48,
    )


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "sounds"
    os.makedirs(out, exist_ok=True)
    write(os.path.join(out, "clip-saved.wav"), clip_saved())
    write(os.path.join(out, "clip-failed.wav"), clip_failed())


if __name__ == "__main__":
    main()
