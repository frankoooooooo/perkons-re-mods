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
| ALGO | engine: **1 = 808 conga**, 2 = membrane, 3 = tabla |
| MODE | the drum or stroke, per engine (see [Modes](#modes)); the middle position is each engine's original sound |
| TUNE | pitch, ±1 octave (noon = base pitch); the strike noise follows it, so higher is brighter |
| DECAY | 30 ms to 3 s, log; fully right holds (drone), as on the stock voices |
| PARAM1 | **Strike** (below) |
| PARAM2 | **Hand** (below) |
| trigger note | transposes, note − 36 semitones |

Retriggering a ringing membrane or tabla damps it over 2 ms before the new strike, so hits
never pile up, even on a drone. The conga restarts from its current level, gliding to the new
velocity over ~1 ms. Velocity sets the level only. Flipping ALGO while a drum rings keeps it
ringing (the knobs still act on it); the next hit fades it out over 2 ms, then plays on the new
engine.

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

## Modes

| MODE | 808 conga | membrane | tabla |
|---|---|---|---|
| 1 | low (tumba), ~165 Hz: longer body, deeper pitch drop | bass, ~120 Hz: fundamental strong, upper modes quiet | bayan, ~110 Hz: the bass drum, 3 partials; Hand's swoop |
| 2 | mid, 250 Hz: the original | tone, 180 Hz: the original | dayan, 290 Hz: the original |
| 3 | high (quinto), ~370 Hz: shorter body, more click | slap, 180 Hz: upper modes and noise up, short fundamental | both: bayan (3 partials) and dayan (5) together; Hand's swoop moves only the bayan |

Strike and Hand work on top of every mode.

## Testing

`tests/test_voice_plauksta.py` (emulator): every engine and mode sounds at its pitch; all knob corners stay
bounded; Strike brightens and Hand damps every engine; the tabla swoops, the loose membrane
falls; TUNE and trigger notes put the fundamental where specified; T60 lands in range; drone
holds and retriggers don't pile up; short decay ends in silence; retrigger doesn't click;
velocity is linear, and a softer retrigger glides; an ALGO flip neither cuts a ringing drum nor
brings an old one back; a bad slot is a patch error; mute fades; tumba rings longer and quinto shorter, bass is darker and slap
brighter, "both" swoops only the bayan; CPU under 800 instructions/sample (measured ~160 for the
membrane, less for the others); a build with Zibens (5), Zvārgulis (6) and Plauksta (7)
together. `tools/render_demo.py` writes demo WAVs.
