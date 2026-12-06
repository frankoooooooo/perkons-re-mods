#!/usr/bin/env python3
"""Render Plauksta demo grooves through the emulated M7 (real message loop and audio
callback) to WAV files for listening.

  cd <perkons-re> && .venv/bin/python <this mod>/tools/render_demo.py [out_dir]

Writes <out_dir>/NN_name.wav (default <perkons-re>/out/plauksta): for each engine a
two-bar hand-drum pattern (trigger notes move the pitch per hit) in each MODE at noon; in
the middle MODE at each end of Strike and Hand and of TUNE; and a drone in each MODE.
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

ENGINES = (('conga', 1), ('membrane', 0), ('tabla', 2))
STEP = 6000                                  # frames per 16th at 120 BPM
DECAY = 2600                                 # ~0.5 s
NOTES = [36, None, 36, 43, None, 36, 41, None, 36, None, 43, 36, None, 41, 36, None]   # None: rest
ACCENT = [127, 0, 80, 110, 0, 70, 100, 0, 127, 0, 90, 70, 0, 110, 80, 0]
MODES = {'conga': ('low', 'mid', 'high'), 'membrane': ('bass', 'tone', 'slap'), 'tabla': ('bayan', 'dayan', 'both')}
MODE_VALUES = (1, 0, 2)                      # panel positions 1, 2, 3
# (name, TUNE, PARAM1 Strike, PARAM2 Hand), in the middle MODE
SETTINGS = [('strike_soft', 2048, 0, 2048), ('strike_hard', 2048, 4095, 2048),
            ('hand_left', 2048, 2048, 0), ('hand_right', 2048, 2048, 4095),
            ('tune_down', 0, 2048, 2048), ('tune_up', 4095, 2048, 2048)]


def render(img, sym, cave, algo, tune, p1, p2, decay, notes, vels, step=STEP, mode=0):
    e = verify.boot(img, sym)
    remap(e, [4, 1, 2, 3], cave)
    e.audio(960)
    out = []
    for n, v in zip(notes, vels):
        voices = [{'params': [2048] * 4} for _ in range(4)]
        voices[0] = {'params': [tune, decay, p1, p2], 'algo': algo, 'mode': mode}
        e.send_voice_state(voices)
        e.pump()
        if n:
            e.send_triggers([True, False, False, False], [(algo, mode), (0, 0), (0, 0), (0, 0)], v, n)
        out += e.audio(step)[0]
    return out


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(FRAMEWORK, 'out', 'plauksta')
    stock = Image.load(require_image('v1.3.0'))
    sym = Symbols(SYMBOLS_V130)
    img, p = build_patched(stock, ['voice_map', 'voice_plauksta'], tempfile.mkdtemp(prefix='pk-pl-demo-'))
    cave = p.cave_symbols['m7host']
    i = 0
    for ename, algo in ENGINES:
        for mname, mode in zip(MODES[ename], MODE_VALUES):
            i += 1
            x = render(img, sym, cave, algo, 2048, 2048, 2048, DECAY, NOTES * 2, ACCENT * 2, mode=mode)
            path = os.path.join(out_dir, f'{i:02d}_{ename}_{mname}.wav')
            write_wav(path, x)
            print(f'{path}  peak {max(map(abs, x))}')
        for sname, tune, p1, p2 in SETTINGS:
            i += 1
            x = render(img, sym, cave, algo, tune, p1, p2, DECAY, NOTES * 2, ACCENT * 2)
            path = os.path.join(out_dir, f'{i:02d}_{ename}_{sname}.wav')
            write_wav(path, x)
            print(f'{path}  peak {max(map(abs, x))}')
        for mname, mode in zip(MODES[ename], MODE_VALUES):
            i += 1                               # DECAY fully right: one hit, held for 2 s
            x = render(img, sym, cave, algo, 2048, 2048, 2048, 4095, [36], [127], step=2 * 48000, mode=mode)
            path = os.path.join(out_dir, f'{i:02d}_{ename}_drone_{mname}.wav')
            write_wav(path, x)
            print(f'{path}  peak {max(map(abs, x))}')


if __name__ == '__main__':
    main()
