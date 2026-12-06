#!/usr/bin/env python3
"""Render Zvārgulis demo grooves through the emulated M7 (real message loop and audio
callback) to WAV files for listening.

  cd <perkons-re> && .venv/bin/python <this mod>/tools/render_demo.py [out_dir]

Writes <out_dir>/NN_name.wav (default <perkons-re>/out/zvargulis): for each engine a
one-bar 16th groove (closed hats with an open one on the offbeat, by DECAY per step) at
noon, at each end of Metal and Character, at each end of TUNE, and a drone.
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
CLOSED, OPEN = 900, 3000                     # DECAY per step
GROOVE = [CLOSED, CLOSED, OPEN, CLOSED] * 4
ACCENT = [127, 70, 110, 70] * 4
# (name, TUNE, PARAM1 Metal, PARAM2 Character)
SETTINGS = [('noon', 2048, 2048, 2048), ('metal_dark', 2048, 0, 2048), ('metal_glassy', 2048, 4095, 2048),
            ('character_soft', 2048, 2048, 0), ('character_hard', 2048, 2048, 4095),
            ('tune_down', 0, 2048, 2048), ('tune_up', 4095, 2048, 2048)]


def render(img, sym, cave, algo, tune, p1, p2, decays, vels, step=STEP):
    e = verify.boot(img, sym)
    remap(e, [4, 1, 2, 3], cave)
    e.audio(960)
    out = []
    for d, v in zip(decays, vels):
        voices = [{'params': [2048] * 4} for _ in range(4)]
        voices[0] = {'params': [tune, d, p1, p2], 'algo': algo, 'mode': 1}
        e.send_voice_state(voices)
        e.pump()
        e.send_triggers([True, False, False, False], [(algo, 1), (0, 0), (0, 0), (0, 0)], v, 36)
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
            x = render(img, sym, cave, algo, tune, p1, p2, GROOVE * 2, ACCENT * 2)
            path = os.path.join(out_dir, f'{i:02d}_{ename}_{sname}.wav')
            write_wav(path, x)
            print(f'{path}  peak {max(map(abs, x))}')
        i += 1                                   # DECAY fully right: one hit, held for 3 s
        x = render(img, sym, cave, algo, 2048, 2048, 2048, [4095], [127], step=3 * 48000)
        path = os.path.join(out_dir, f'{i:02d}_{ename}_drone.wav')
        write_wav(path, x)
        print(f'{path}  peak {max(map(abs, x))}')


if __name__ == '__main__':
    main()
