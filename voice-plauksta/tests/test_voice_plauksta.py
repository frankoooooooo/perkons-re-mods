"""Plauksta on the M7, through main()'s message loop and the real audio callback, as a
voice-map engine. Needs arm-none-eabi-gcc."""
import itertools
import math
import os
import shutil
import tempfile
import unittest

from fixtures import SYMBOLS_V130, build_patched, require_image
from perkons import verify
from perkons.emu import Symbols
from perkons.fwimage import Image
from perkons.mods import mod_dirs
from perkons.patch import PatchError
from perkons.voicemap import remap


def stream(e, n):
    """Like e.audio(n) for output 1 (index 0), but contiguous across calls: perkons-re's
    audio() renders 64 frames per pass while counting 32, so it drops every other chunk.
    Ask for a multiple of 64 frames, or the rest of the last pass is dropped too."""
    import struct
    cb = e.r32(e.sym.g['render_fn_ptr'])
    buf = e.sym.mem['audio_dma_buf']
    out = []
    while len(out) < n:
        for half in (0, 1):
            for block in (0, 1):
                e.call(cb, block, half)
                if block == 1:
                    out += struct.unpack('<64h', e.uc.mem_read(buf + (half * 0x40 + 0x80) * 2, 0x80))[0::2]
    return out[:n]

SR = 48000
POS1, POS2, POS3 = 1, 0, 2           # switch values for panel positions 1, 2, 3
CONGA, MEMBRANE, TABLA = POS1, POS2, POS3
ENGINES = (CONGA, MEMBRANE, TABLA)
LOW, MID, HIGH = POS1, POS2, POS3
MODES = (LOW, MID, HIGH)
BASE = {CONGA: 250.0, MEMBRANE: 180.0, TABLA: 290.0}                  # MID: the original sounds
BASE_OF = {(CONGA, LOW): 165.0, (CONGA, MID): 250.0, (CONGA, HIGH): 370.0,
           (MEMBRANE, LOW): 120.0, (MEMBRANE, MID): 180.0, (MEMBRANE, HIGH): 180.0,
           (TABLA, LOW): 110.0, (TABLA, MID): 290.0, (TABLA, HIGH): 290.0}     # tabla HIGH: both
NEUTRAL_HAND = {CONGA: 0, MEMBRANE: 2048, TABLA: 0}     # no damping, no glide
DRONE = 4095


def env(x, w=480):
    return [max(abs(v) for v in x[i:i + w]) for i in range(0, len(x) - w + 1, w)]


def t60(x, w=96):
    """T60 (s) from the decay slope after the peak (dB regression on a 2 ms envelope)."""
    e = env(x, w)
    pk = max(e)
    ip = e.index(pk)
    pts = [(i * w / SR, 20 * math.log10(v / pk)) for i, v in enumerate(e[ip:]) if v > pk * 1e-3]
    pts = [p for p in pts if p[1] < -3] or pts
    n = len(pts)
    mx, my = sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
    slope = sum((p[0] - mx) * (p[1] - my) for p in pts) / (sum((p[0] - mx) ** 2 for p in pts) or 1)
    return -60 / slope if slope < 0 else float('inf')


def power(x, f):
    """Goertzel power at f Hz."""
    k = 2 * math.cos(2 * math.pi * f / SR)
    s1 = s2 = 0.0
    for v in x:
        s1, s2 = v + k * s1 - s2, s1
    return s1 * s1 + s2 * s2 - k * s1 * s2


def is_fundamental(x, f):
    """f is a clear spectral peak: well above a semitone either side."""
    return power(x, f) > 4 * max(power(x, f * 2 ** (1 / 12)), power(x, f * 2 ** (-1 / 12)))


def brightness(seg):
    d = [b - a for a, b in zip(seg, seg[1:])]
    rms = (sum(v * v for v in seg) / len(seg)) ** .5 or 1
    return (sum(v * v for v in d) / len(d)) ** .5 / rms


def t60_of_knob(d):
    return 0.03 * 2 ** (d / 4095 / 0.99 * math.log2(3 / 0.03))


@unittest.skipUnless(shutil.which('arm-none-eabi-gcc'), 'arm-none-eabi-gcc not installed')
class TestPlauksta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = Image.load(require_image('v1.3.0'))
        cls.sym = Symbols(SYMBOLS_V130)
        cls.tmp = tempfile.mkdtemp(prefix='pk-pl-')
        cls.img, p = build_patched(cls.stock, ['voice_map', 'voice_plauksta'], cls.tmp + '/a')
        cls.cave = p.cave_symbols['m7host']

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # -- helpers -------------------------------------------------------------------------
    def machine(self, out=0):
        """Booted M7 with plauksta on `out` (engine 5: map value 4)."""
        e = verify.boot(self.img, self.sym)
        m = [0, 1, 2, 3]
        m[out] = 4
        remap(e, m, self.cave)
        e.audio(960)
        return e

    def play(self, e, params, algo=CONGA, mode=MID, note=36, vel=127, n=4800, out=0, trig=True, mute=0):
        voices = [{'params': [2048] * 4} for _ in range(4)]
        voices[out] = {'params': list(params), 'algo': algo, 'mode': mode, 'mute': mute}
        e.send_voice_state(voices)
        e.pump()
        if trig:
            am = [(0, 0)] * 4
            am[out] = (algo, mode)
            e.send_triggers([o == out for o in range(4)], am, vel, note)
        return e.audio(n)[out]

    def neutral(self, a, tune=2048, decay=2048, strike=0):
        return [tune, decay, strike, NEUTRAL_HAND[a]]

    # -- wiring ---------------------------------------------------------------------------
    def test_remap_to_plauksta_and_back(self):
        e = self.machine(1)
        self.assertEqual(e.class_of(e.slot(1)), 'cPlauksta')
        self.assertGreater(max(map(abs, self.play(e, [2048] * 4, out=1))), 1000)
        remap(e, [0, 1, 2, 3], self.cave)
        self.assertEqual(e.class_of(e.slot(1)), 'cSecondSlot')

    def test_needs_voice_map(self):
        with self.assertRaises(PatchError):
            build_patched(self.stock, ['voice_plauksta'], self.tmp + '/b')

    @unittest.skipUnless(any(os.path.basename(d) == 'voice-zibens' for d in mod_dirs()) and
                         any(os.path.basename(d) == 'voice-zvargulis' for d in mod_dirs()),
                         'voice-zibens and voice-zvargulis not in PERKONS_MODS')
    def test_combined_with_zibens_and_zvargulis(self):
        """Engines 5, 6, 7 side by side: slots and names don't clash, each plays."""
        img, p = build_patched(self.stock, ['voice_map', 'voice_zibens:5', 'voice_zvargulis:6', 'voice_plauksta:7'],
                               self.tmp + '/c')
        e = verify.boot(img, self.sym)
        remap(e, [4, 5, 6, 3], p.cave_symbols['m7host'])
        self.assertEqual([e.class_of(e.slot(o)) for o in range(4)],
                         ['cZibens', 'cZvargulis', 'cPlauksta', 'cFourthSlot'])
        e.audio(960)
        voices = [{'params': [2048] * 4, 'algo': POS1, 'mode': POS1} for _ in range(4)]
        e.send_voice_state(voices)
        e.pump()
        e.send_triggers([1, 1, 1, 0], [(POS1, POS1)] * 4, 127, 36)
        x = e.audio(4800)
        for o in range(3):
            self.assertGreater(max(map(abs, x[o])), 1000, f'output {o} plays')

    # -- sound ------------------------------------------------------------------------------
    def test_every_engine_and_mode_sounds_and_differs(self):
        out = {(a, m): self.play(self.machine(), [2048] * 4, algo=a, mode=m) for a in ENGINES for m in MODES}
        for k, x in out.items():
            with self.subTest(engine_mode=k):
                self.assertGreater(max(map(abs, x)), 3000)
                self.assertLess(max(map(abs, x)), 16000)
        self.assertEqual(len({tuple(x) for x in out.values()}), 9, 'nine different sounds')

    def test_knob_corners_stay_bounded(self):
        for a in ENGINES:
            for m in MODES:
                e = self.machine()
                for params in itertools.product((0, 2048, 4095), repeat=4):
                    with self.subTest(engine=a, mode=m, params=params):
                        x = self.play(e, params, algo=a, mode=m, n=1440)
                        self.assertLess(max(map(abs, x)), 32000)
                        self.assertGreater(max(map(abs, x)), 300)

    def test_strike_brightens(self):
        for a in ENGINES:
            with self.subTest(engine=a):
                b = [brightness(self.play(self.machine(), self.neutral(a, strike=s), algo=a, n=2400)[:1200])
                     for s in (0, 4095)]
                self.assertGreater(b[1], 1.3 * b[0])

    def test_hand_damps(self):
        for a in ENGINES:
            with self.subTest(engine=a):
                ring = t60(self.play(self.machine(), [2048, 2600, 0, NEUTRAL_HAND[a]], algo=a, n=48000))
                muted = t60(self.play(self.machine(), [2048, 2600, 0, 4095], algo=a, n=48000))
                self.assertLess(muted, 0.5 * ring)

    def test_tabla_hand_swoops_up(self):
        x = self.play(self.machine(), [2048, DRONE, 0, 4095], algo=TABLA, n=48000)[24000:]
        self.assertTrue(is_fundamental(x, BASE[TABLA] * 2 ** (7 / 12)), '+7 semitones after the swoop')

    def test_membrane_loose_head_falls(self):
        x = self.play(self.machine(), [2048, DRONE, 0, 0], algo=MEMBRANE, n=24000)
        self.assertGreater(power(x[:1920], BASE[MEMBRANE] * 2 ** (1 / 12)), power(x[:1920], BASE[MEMBRANE]) * 0.5)
        self.assertTrue(is_fundamental(x[14400:], BASE[MEMBRANE]), 'settles on the fundamental')

    def test_tabla_both_swoops_only_the_bayan(self):
        x = self.play(self.machine(), [2048, DRONE, 0, 4095], algo=TABLA, mode=HIGH, n=48000)[24000:]
        self.assertTrue(is_fundamental(x, 110 * 2 ** (7 / 12)), 'the bayan rose +7 semitones')
        self.assertTrue(is_fundamental(x, 290), 'the dayan stayed put')

    def test_conga_modes_body(self):
        """Tumba rings longest, quinto shortest."""
        t = {m: t60(self.play(self.machine(), [2048, 2600, 0, 0], mode=m, n=48000)) for m in MODES}
        self.assertGreater(t[LOW], 1.2 * t[MID])
        self.assertLess(t[HIGH], 0.8 * t[MID])

    def test_membrane_modes(self):
        """Bass: darker than tone; slap: brighter, and its fundamental dies sooner."""
        x = {m: self.play(self.machine(), [2048, 2600, 2048, 2048], algo=MEMBRANE, mode=m, n=24000) for m in MODES}
        b = {m: brightness(x[m][:2400]) for m in MODES}
        self.assertLess(b[LOW], b[MID])
        self.assertGreater(b[HIGH], b[MID])
        fund_left = lambda m: power(x[m][14400:], BASE_OF[(MEMBRANE, m)]) / power(x[m][:4800], BASE_OF[(MEMBRANE, m)])  # noqa: E731
        self.assertLess(fund_left(HIGH), 0.5 * fund_left(MID))

    # -- pitch ------------------------------------------------------------------------------
    def test_every_mode_sits_at_its_pitch(self):
        for a in ENGINES:
            for m in MODES:
                with self.subTest(engine=a, mode=m):
                    x = self.play(self.machine(), self.neutral(a, decay=DRONE), algo=a, mode=m, n=33600)[9600:]
                    self.assertTrue(is_fundamental(x, BASE_OF[(a, m)]))
                    if (a, m) == (TABLA, HIGH):
                        self.assertTrue(is_fundamental(x, 110), 'both: the bayan sounds too')

    def test_tune_moves_the_fundamental(self):
        for a in ENGINES:
            for tune, ratio in ((0, 0.5), (2048, 1.0), (4095, 2.0)):
                with self.subTest(engine=a, tune=tune):
                    x = self.play(self.machine(), self.neutral(a, tune=tune, decay=DRONE), algo=a, n=33600)[9600:]
                    self.assertTrue(is_fundamental(x, BASE[a] * ratio))

    def test_trigger_note_transposes(self):
        for a in ENGINES:
            for note, st in ((24, -12), (43, 7)):
                with self.subTest(engine=a, note=note):
                    x = self.play(self.machine(), self.neutral(a, decay=DRONE), algo=a, note=note, n=33600)[9600:]
                    self.assertTrue(is_fundamental(x, BASE[a] * 2 ** (st / 12)))

    # -- envelope ---------------------------------------------------------------------------
    def test_decay_range(self):
        for a in ENGINES:
            for d in (0, 2048):
                with self.subTest(engine=a, decay=d):
                    x = self.play(self.machine(), self.neutral(a, decay=d), algo=a, n=48000)
                    self.assertLess(abs(math.log(t60(x) / t60_of_knob(d))), math.log(1.4), t60(x))

    def test_drone_holds(self):
        for a in ENGINES:
            for m in MODES:
                with self.subTest(engine=a, mode=m):
                    x = self.play(self.machine(), self.neutral(a, decay=DRONE), algo=a, mode=m, n=48000)
                    e_ = env(x)
                    self.assertGreater(min(e_[20:]), 0.3 * max(e_[20:]), 'maximum DECAY holds')
                    rms = lambda s: (sum(v * v for v in s) / len(s)) ** .5    # noqa: E731
                    self.assertGreater(rms(x[-9600:]), 0.7 * rms(x[19200:28800]), 'and doesn\'t fade')

    def test_drone_retriggers_stay_bounded(self):
        """Hits on a droning drum don't pile up: the ringing head is choked first."""
        for a in ENGINES:
            with self.subTest(engine=a):
                e = self.machine()
                peaks = [max(map(abs, self.play(e, [2048, DRONE, 4095, 2048], algo=a, n=2400))) for _ in range(8)]
                self.assertLess(max(peaks[4:]), 1.25 * max(peaks[:4]), 'no growth hit after hit')
                self.assertLess(max(peaks), 32000)

    def test_silent_after_short_decay(self):
        for a in ENGINES:
            for m in MODES:
                with self.subTest(engine=a, mode=m):
                    x = self.play(self.machine(), [2048, 0, 2048, 2048], algo=a, mode=m, n=24000)
                    self.assertEqual(max(map(abs, x[-4800:])), 0)

    def test_retrigger_does_not_click(self):
        for a in ENGINES:
            with self.subTest(engine=a):
                e = self.machine()
                self.play(e, [2048, 3000, 0, NEUTRAL_HAND[a]], algo=a, n=64, trig=False)
                am = [(a, POS2)] + [(0, 0)] * 3
                e.send_triggers([1, 0, 0, 0], am, 127, 36)
                first = stream(e, 2304)                     # a multiple of 64: nothing dropped
                e.send_triggers([1, 0, 0, 0], am, 127, 36)
                again = stream(e, 480)
                jump = lambda s: max(abs(q - p) for p, q in zip(s, s[1:]))    # noqa: E731
                # the retrigger is no steeper than a fresh hit's own attack
                self.assertLess(jump(first[-1:] + again[:160]), 1.3 * jump(first[:160]))

    def test_softer_retrigger_does_not_click(self):
        """A softer hit on a ringing conga glides to its level instead of jumping."""
        e = self.machine()
        self.play(e, [2048, DRONE, 0, 0], algo=CONGA, n=64, trig=False)
        am = [(CONGA, MID)] + [(0, 0)] * 3
        e.send_triggers([1, 0, 0, 0], am, 127, 36)
        first = stream(e, 2304)
        e.send_triggers([1, 0, 0, 0], am, 30, 36)
        again = stream(e, 480)
        jump = lambda s: max(abs(q - p) for p, q in zip(s, s[1:]))    # noqa: E731
        self.assertLess(jump(first[-1:] + again[:160]), 1.3 * jump(first[-480:]))

    def test_algo_change_leaves_no_ghost(self):
        """A droning membrane left by an ALGO flip doesn't come back with the next hit."""
        fresh = max(map(abs, self.play(self.machine(), self.neutral(MEMBRANE, decay=DRONE), algo=MEMBRANE,
                                       vel=8, n=4800)))
        e = self.machine()
        self.play(e, self.neutral(MEMBRANE, decay=DRONE), algo=MEMBRANE, n=4800)
        self.play(e, self.neutral(CONGA, decay=0), algo=CONGA, n=9600)      # rings out as a conga
        back = max(map(abs, self.play(e, self.neutral(MEMBRANE, decay=DRONE), algo=MEMBRANE, vel=8, n=4800)))
        self.assertLess(back, 1.5 * fresh)

    def test_algo_change_while_ringing_fades(self):
        """Flipping ALGO doesn't cut a ringing drum: it rings on, then fades into the next hit."""
        e = self.machine()
        self.play(e, self.neutral(CONGA, decay=DRONE), algo=CONGA, n=4800)
        # DECAY stays at drone: the knobs still act on the ringing conga until the next hit
        x = self.play(e, self.neutral(MEMBRANE, decay=DRONE), algo=MEMBRANE, n=4800, trig=False)
        self.assertGreater(min(env(x)), 1000, 'the conga rings on after the flip')
        y = self.play(e, self.neutral(MEMBRANE, decay=DRONE), algo=MEMBRANE, n=4800)
        self.assertLess(max(map(abs, y[:96])), 1.1 * max(map(abs, x[-480:])), 'faded, not cut or stacked')
        self.assertGreater(max(map(abs, y[96:])), 1000, 'then the membrane hit plays')

    def test_bad_slot_is_a_patch_error(self):
        with self.assertRaises(PatchError):
            build_patched(self.stock, ['voice_map', 'voice_plauksta:x'], self.tmp + '/d')

    def test_velocity_is_linear(self):
        for a in ENGINES:
            with self.subTest(engine=a):
                pk = {v: max(map(abs, self.play(self.machine(), self.neutral(a, decay=DRONE), algo=a, vel=v, n=2400)))
                      for v in (127, 64)}
                self.assertAlmostEqual(pk[64] / pk[127], 64 / 127, delta=0.03)

    def test_mute_fades_like_a_stock_slot(self):
        e = self.machine()
        self.play(e, [2048, DRONE, 2048, 0], n=960)
        x = self.play(e, [2048, DRONE, 2048, 0], trig=False, mute=1, n=1440)
        self.assertGreater(max(map(abs, x[:96])), 500, 'fades, not cuts')
        self.assertEqual(max(map(abs, x[720:])), 0, 'silent ~10 ms after mute')

    # -- cost -------------------------------------------------------------------------------
    def test_cpu(self):
        heaviest = {CONGA: [4095, DRONE, 4095, 0], MEMBRANE: [4095, DRONE, 4095, 0],    # gliding: coefs follow
                    TABLA: [4095, DRONE, 4095, 4095]}
        for (a, params), m in itertools.product(heaviest.items(), MODES):
            with self.subTest(engine=a, mode=m):
                e = self.machine()
                self.play(e, params, algo=a, mode=m, n=48)          # mid-strike and mid-glide
                base = verify.boot(self.img, self.sym)
                self.play(base, params, algo=a, mode=m, n=48)
                counts = []
                for sysm in (e, base):
                    sysm.count_insns(True)
                    sysm.insn_count = 0
                    sysm.audio(960)
                    counts.append(sysm.insn_count / 960)
                    sysm.count_insns(False)
                extra = counts[0] - counts[1]
                print(f'\nPlauksta engine {a} mode {m}: ~{extra:.0f} instructions per sample more than stock output 1')
                self.assertLess(extra, 800)
