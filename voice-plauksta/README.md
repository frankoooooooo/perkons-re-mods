# voice-plauksta

Hand drums for the Pērkons, on any of the four voices: an 808-style conga, a modal
membrane (congas, djembe), and a tabla with its near-harmonic loaded head. *Plauksta* is
Latvian for the palm of the hand.

Based on official Pērkons firmware **1.3.0**. Unofficial; not affiliated with Erica Synths.
**Status: built and emulator-tested, not yet tuned by ear or tried on hardware.**

## Getting it

A [voice map](https://github.com/kiteless/perkons-re/blob/main/docs/voice-map.md) engine,
like voice-zibens: build firmware with **voice_plauksta** (and `voice_map`), then choose its
column on the engine page (KIT + MOD) in a voice's row. The analog VCF, CUTOFF, DRIVE, FX
send and LEVEL stay with the voice.

## Controls

| control | what it does |
|---|---|
| ALGO | engine: **1 = 808 conga** (250 Hz), 2 = membrane (180 Hz), 3 = tabla (290 Hz) |
| MODE | not used yet (see [Planned modes](#planned-modes)); each engine plays its middle mode |
| TUNE | pitch, ±1 octave (noon = base pitch); the strike noise follows it, so higher is brighter |
| DECAY | 30 ms to 3 s, log; fully right holds (drone), as on the stock voices |
| PARAM1 | **Strike** (below) |
| PARAM2 | **Hand** (below) |
| trigger note | transposes, note − 36 semitones |

Retriggering a ringing membrane or tabla damps it over 2 ms before the new strike, so hits
never pile up, even on a drone. The conga restarts from its current level. Velocity sets the
level only.

| PARAM1 Strike | left | right |
|---|---|---|
| 808 conga | soft, small pitch drop, no click | hard, deep pitch drop, loud click |
| membrane | centre: low modes, warm | edge: upper modes and noise, slap |
| tabla | soft stroke, few partials | sharp stroke, all partials |

| PARAM2 Hand | left | right |
|---|---|---|
| 808 conga | ringing | palm-muted (click kept) |
| membrane | loose head: pitch falls ~1 semitone after the hit (noon: neither) | tight, muted: short and dry |
| tabla | no glide | glide up to +7 semitones after the hit (the swoop), plus damping |

## Planned modes

Not built yet; for review after listening. MODE would pick:

| MODE | 808 conga | membrane | tabla |
|---|---|---|---|
| 1 | low (~165 Hz) | bass: fundamental strong | dayan |
| 2 (today's sound) | mid (~250 Hz) | tone: balanced | bayan: bass drum, glide applies |
| 3 | high (~370 Hz) | slap: upper modes and noise, short fundamental | both together |

The engines play the middle column for now; dayan stands in for the tabla's middle mode.

## Testing

`tests/test_voice_plauksta.py` (emulator): every engine sounds; all knob corners stay
bounded; Strike brightens and Hand damps every engine; the tabla swoops, the loose membrane
falls; TUNE and trigger notes put the fundamental where specified; T60 lands in range; drone
holds and retriggers don't pile up; short decay ends in silence; retrigger doesn't click;
velocity is linear; mute fades; CPU under 800 instructions/sample (measured ~160 for the
membrane, less for the others); a build with Zibens (5), Zvārgulis (6) and Plauksta (7)
together. `tools/render_demo.py` writes demo WAVs.
