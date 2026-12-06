#!/usr/bin/env python3
"""Render Zvārgulis demo grooves through the emulated M7 (real message loop and audio
callback) to WAV files for listening.

  cd <perkons-re> && .venv/bin/python <this mod>/tools/render_demo.py [out_dir]

Writes <out_dir>/NN_name.wav (default <perkons-re>/out/zvargulis): for each engine a
16th groove (closed hats, an open one on each offbeat that the next closed one chokes:
MODE per step) at noon, at each end of Metal and Character and of TUNE; a ride on the
cymbal mode; and a drone in each mode.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MODS = os.path.abspath(os.path.join(HERE, '..', '..'))
FRAMEWORK = next((p for p in (os.environ.get('PERKONS_RE', ''), os.getcwd(),
                              os.path.join(MODS, '..', 'perkons-re'), os.path.join(MODS, '..', 'perkons'))
                  if p and os.path.isfile(os.path.join(p, 'tools', 'run_tests.py'))), None)
if not FRAMEWORK:
    sys.exit('run from perkons-re, or set PERKONS_RE')
sys.path[:0] = [os.path.join(FRAMEWORK, 'tests'), os.path.join(FRAMEWORK, 'tools'), FRAMEWORK]
os.environ['PERKONS_MODS'] = os.pathsep.join(filter(None, [os.environ.get('PERKONS_MODS'), MODS]))

from fixtures import SYMBOLS_V130, build_patched, require_image  # noqa: E402
from perkons import verify  # noqa: E402
from perkons.emu import Symbols, write_wav  # noqa: E402
from perkons.fwimage import Image  # noqa: E402
from perkons.voicemap import remap  # noqa: E402

ENGINES = (('808', 1), ('909', 0), ('cr78', 2))
STEP = 6000                                  # frames per 16th at 120 BPM
CLOSED, OPEN, CYMBAL = 1, 0, 2               # MODE switch values
GROOVE = [(2048, CLOSED, 127), (2048, CLOSED, 70), (2048, OPEN, 110), (2048, CLOSED, 70)] * 4
RIDE = [(1400, CYMBAL, 127), (1400, CYMBAL, 0), (1400, CYMBAL, 80), (1400, CYMBAL, 0)] * 4   # 0: rest
# (name, TUNE, PARAM1 Metal, PARAM2 Character)
SETTINGS = [('noon', 2048, 2048, 2048), ('metal_dark', 2048, 0, 2048), ('metal_glassy', 2048, 4095, 2048),
            ('character_soft', 2048, 2048, 0), ('character_hard', 2048, 2048, 4095),
            ('tune_down', 0, 2048, 2048), ('tune_up', 4095, 2048, 2048)]


def render(img, sym, cave, algo, tune, p1, p2, steps, step=STEP):
    """steps: [(DECAY, MODE, velocity)], velocity 0 = rest."""
    e = verify.boot(img, sym)
    remap(e, [4, 1, 2, 3], cave)
    e.audio(960)
    out = []
    for d, mode, v in steps:
        voices = [{'params': [2048] * 4} for _ in range(4)]
        voices[0] = {'params': [tune, d, p1, p2], 'algo': algo, 'mode': mode}
        e.send_voice_state(voices)
        e.pump()
        if v:
            e.send_triggers([True, False, False, False], [(algo, mode), (0, 0), (0, 0), (0, 0)], v, 36)
        out += e.audio(step)[0]
    return out


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(FRAMEWORK, 'out', 'zvargulis')
    stock = Image.load(require_image('v1.3.0'))
    sym = Symbols(SYMBOLS_V130)
    img, p = build_patched(stock, ['voice_map', 'voice_zvargulis'], tempfile.mkdtemp(prefix='pk-zv-demo-'))
    cave = p.cave_symbols['m7host']
    i = 0
    for ename, algo in ENGINES:
        for sname, tune, p1, p2 in SETTINGS:
            i += 1
            x = render(img, sym, cave, algo, tune, p1, p2, GROOVE * 2)
            path = os.path.join(out_dir, f'{i:02d}_{ename}_{sname}.wav')
            write_wav(path, x)
            print(f'{path}  peak {max(map(abs, x))}')
        i += 1
        x = render(img, sym, cave, algo, 2048, 2048, 2048, RIDE * 2)
        path = os.path.join(out_dir, f'{i:02d}_{ename}_cymbal_ride.wav')
        write_wav(path, x)
        print(f'{path}  peak {max(map(abs, x))}')
        for mname, mode in (('closed', CLOSED), ('open', OPEN), ('cymbal', CYMBAL)):
            i += 1                               # DECAY fully right: one hit, held for 2 s
            x = render(img, sym, cave, algo, 2048, 2048, 2048, [(4095, mode, 127)], step=2 * 48000)
            path = os.path.join(out_dir, f'{i:02d}_{ename}_drone_{mname}.wav')
            write_wav(path, x)
            print(f'{path}  peak {max(map(abs, x))}')


if __name__ == '__main__':
    main()
