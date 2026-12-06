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
| MODE | not used yet (see [Planned modes](#planned-modes)) |
| TUNE | moves the whole metal cluster, oscillators and filters together, ±1 octave (noon = original): higher is brighter |
| DECAY | 15 ms (closed) to 2.5 s (open), log; fully right holds (drone), as on the stock voices |
| PARAM1 | **Metal** (below) |
| PARAM2 | **Character** (below) |
| trigger note | transposes the cluster, note − 36 semitones |

Retriggering a voice starts the new hit from the current level, so a short-DECAY hit after a
long one chokes it, like a closed hat after an open one. Only the same voice is choked.
Velocity sets the level only.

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

## Planned modes

Not built yet; for review after listening. MODE would pick:

| MODE | 808 | 909 | CR-78 |
|---|---|---|---|
| 1 closed | DECAY 15–300 ms | near-linear fall | short noise burst |
| 2 open | DECAY 120 ms–2.5 s | longer tail | longer burst |
| 3 cymbal | DECAY 0.6–8 s, low band louder, two-stage decay | ride-like tail | wide, long |

## Testing

`tests/test_voice_zvargulis.py` (emulator): every engine sounds; all knob corners stay
bounded; macros change every engine; TUNE and trigger notes brighten as specified; T60 lands
in range; drone holds; short decay ends in silence; open→closed chokes; retrigger doesn't
click; velocity is linear; mute fades; CPU under 800 instructions/sample (measured ~340 for
808 and 909, ~110 for CR-78). `tools/render_demo.py` writes demo WAVs.
