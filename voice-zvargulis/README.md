# voice-zvargulis

Circuit-modelled hi-hats for the Pērkons, on any of the four voices: an 808-style six-square
metal cluster, a 909-style ring-modulated source crushed to a few bits, and CR-78-style tuned
noise. No samples. *Zvārgulis* is Latvian for a small bell or rattle.

Based on official Pērkons firmware **1.3.0**. Unofficial; not affiliated with Erica Synths.
**Status: built and emulator-tested, not yet tuned by ear or tried on hardware.**

## Getting it

A [voice map](https://github.com/kiteless/perkons-re/blob/main/docs/voice-map.md) engine,
like voice-zibens: build firmware with **voice_zvargulis** (and `voice_map`), then choose its
column on the engine page (KIT + MOD) in a voice's row. The analog VCF, CUTOFF, DRIVE, FX
send and LEVEL stay with the voice.

## Controls

| control | what it does |
|---|---|
| ALGO | engine: **1 = 808**, 2 = 909, 3 = CR-78 |
| MODE | **1 = closed**, 2 = open, 3 = cymbal (see [Modes](#modes)) |
| TUNE | moves the whole metal cluster, oscillators and filters together, ±1 octave (noon = original): higher is brighter |
| DECAY | per mode: closed 15–300 ms, open 120 ms–2.5 s, cymbal 0.6–8 s, log; fully right holds (drone) in every mode, as on the stock voices |
| PARAM1 | **Metal** (below) |
| PARAM2 | **Character** (below) |
| trigger note | transposes the cluster, note − 36 semitones |

Retriggering a voice starts the new hit from the current level, so a closed hit after an
open or cymbal one chokes it, as on a real hat. Flip MODE per step (or keep DECAY short) for
closed / open patterns on one voice. Only the same voice is choked.
Velocity sets the level only; a new velocity on a ringing hat glides in over ~1 ms.

Noon on both macros is the authentic sound.

| PARAM1 Metal | left | right |
|---|---|---|
| 808 | oscillators pulled together, band-passes down an octave: dark, dubby | ratios spread, filters up: glassy |
| 909 | less ring-mod, more noise: soft | full ring-mod, narrow band-pass: hard, tinny |
| CR-78 | pure noise, low wide band-pass | metallic beat (two detuned squares), narrow high band-pass |

| PARAM2 Character | left | right |
|---|---|---|
| 808 | soft ~3 ms attack | click transient and drive in the VCA |
| 909 | 12-bit / 32 kHz (clean); noon 6-bit / ~31 kHz | 4-bit / 11 kHz (crunchy) |
| CR-78 | smoothed noise | grain scatter: ±2 ms timing and ±3 dB level per hit |

## Modes

| MODE | DECAY | 808 | 909 | CR-78 |
|---|---|---|---|---|
| 1 closed | 15–300 ms | one exponential fall | near-linear fall | short noise burst |
| 2 open | 120 ms–2.5 s | one exponential fall | linear drop, then a long tail | longer burst |
| 3 cymbal | 0.6–8 s | low band louder, lower high-pass; quick drop, then the tail | brighter, wider, more ring-mod; quick drop, then the tail | wider noise, a little metallic beat; quick drop, then the tail |

In the two-stage falls DECAY sets the tail's T60. The macros work the same in every mode.

## Testing

`tests/test_voice_zvargulis.py` (emulator): every engine and mode sounds; all knob corners stay
bounded; macros change every engine; TUNE and trigger notes brighten as specified; T60 lands
in range; drone holds; short decay ends in silence; open→closed chokes; retrigger doesn't
click; velocity is linear, and a softer retrigger glides; a bad slot is a patch error; mute fades; every engine × mode has its own sound, DECAY range and
drone, cymbals fall in two stages; CPU under 800 instructions/sample in every mode (measured
~340 for 808 and 909, ~110 for CR-78). `tools/render_demo.py` writes demo WAVs.
