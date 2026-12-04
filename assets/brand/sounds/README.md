# Sounds

| File | Plays when |
| --- | --- |
| `clip-saved.wav` | a clip has been saved (two soft rising notes, 0.4 s) |
| `clip-failed.wav` | saving a clip failed (two lower falling notes, 0.48 s) |

Both are original: synthesised by [`../source/sounds.py`](../source/sounds.py) from plain sine waves, with no samples or recordings. They're dedicated to the public domain under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).

48 kHz, 16-bit mono WAV, peaks at −13 dBFS (saved) and −16 dBFS (failed). Regenerate them with:

```sh
python3 assets/brand/source/sounds.py assets/brand/sounds
```
