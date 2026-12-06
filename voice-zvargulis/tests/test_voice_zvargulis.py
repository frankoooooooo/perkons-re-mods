"""Zvārgulis on the M7, through main()'s message loop and the real audio callback, as a
voice-map engine. Needs arm-none-eabi-gcc."""
import itertools
import math
import shutil
import tempfile
import unittest

from fixtures import SYMBOLS_V130, build_patched, require_image
from perkons import verify
from perkons.emu import Symbols
from perkons.fwimage import Image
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
E808, E909, ECR78 = POS1, POS2, POS3
ENGINES = (E808, E909, ECR78)
CLOSED, OPEN, CYMBAL = POS1, POS2, POS3
MODES = (CLOSED, OPEN, CYMBAL)
T60_RANGE = {CLOSED: (0.015, 0.3), OPEN: (0.12, 2.5), CYMBAL: (0.6, 8.0)}     # DECAY 0 .. just below the drone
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


def brightness(seg):
    """First-difference RMS / RMS: higher = more high-frequency energy."""
    d = [b - a for a, b in zip(seg, seg[1:])]
    rms = (sum(v * v for v in seg) / len(seg)) ** .5 or 1
    return (sum(v * v for v in d) / len(d)) ** .5 / rms


def t60_of_knob(d, mode=OPEN):
    lo, hi = T60_RANGE[mode]
    return lo * 2 ** (d / 4095 / 0.99 * math.log2(hi / lo))


def tail_t60(x, w=480):
    """T60 (s) of the tail: the slope once the envelope is 15-45 dB down."""
    e = env(x, w)
    pk = max(e)
    pts = [(i * w / SR, 20 * math.log10(v / pk)) for i, v in enumerate(e) if v and -45 < 20 * math.log10(v / pk) < -15]
    n = len(pts)
    mx, my = sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
    slope = sum((p[0] - mx) * (p[1] - my) for p in pts) / (sum((p[0] - mx) ** 2 for p in pts) or 1)
    return -60 / slope if slope < 0 else float('inf')


@unittest.skipUnless(shutil.which('arm-none-eabi-gcc'), 'arm-none-eabi-gcc not installed')
class TestZvargulis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = Image.load(require_image('v1.3.0'))
        cls.sym = Symbols(SYMBOLS_V130)
        cls.tmp = tempfile.mkdtemp(prefix='pk-zv-')
        cls.img, p = build_patched(cls.stock, ['voice_map', 'voice_zvargulis'], cls.tmp + '/a')
        cls.cave = p.cave_symbols['m7host']

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # -- helpers -------------------------------------------------------------------------
    def machine(self, out=0):
        """Booted M7 with zvargulis on `out` (engine 5: map value 4)."""
        e = verify.boot(self.img, self.sym)
        m = [0, 1, 2, 3]
        m[out] = 4
        remap(e, m, self.cave)
        e.audio(960)
        return e

    def play(self, e, params, algo=E808, mode=OPEN, note=36, vel=127, n=4800, out=0, trig=True, mute=0):
        voices = [{'params': [2048] * 4} for _ in range(4)]
        voices[out] = {'params': list(params), 'algo': algo, 'mode': mode, 'mute': mute}
        e.send_voice_state(voices)
        e.pump()
        if trig:
            am = [(0, 0)] * 4
            am[out] = (algo, mode)
            e.send_triggers([o == out for o in range(4)], am, vel, note)
        return e.audio(n)[out]

    # -- wiring ---------------------------------------------------------------------------
    def test_remap_to_zvargulis_and_back(self):
        e = self.machine(2)
        self.assertEqual(e.class_of(e.slot(2)), 'cZvargulis')
        self.assertGreater(max(map(abs, self.play(e, [2048, 2048, 2048, 2048], out=2))), 1000)
        remap(e, [0, 1, 2, 3], self.cave)
        self.assertEqual(e.class_of(e.slot(2)), 'cThirdSlot')

    def test_needs_voice_map(self):
        with self.assertRaises(PatchError):
            build_patched(self.stock, ['voice_zvargulis'], self.tmp + '/b')

    # -- sound ------------------------------------------------------------------------------
    def test_every_engine_and_mode_sounds_and_differs(self):
        out = {(a, m): self.play(self.machine(), [2048, 2048, 2048, 2048], algo=a, mode=m, n=9600)
               for a in ENGINES for m in MODES}
        for k, x in out.items():
            with self.subTest(engine_mode=k):
                self.assertGreater(max(map(abs, x)), 3000)
                self.assertLess(max(map(abs, x)), 16000)
        self.assertEqual(len({tuple(x) for x in out.values()}), 9, 'nine different sounds')

    def test_knob_corners_stay_bounded(self):
        """Every engine and mode at 0 / 2048 / 4095 on all four knobs: sound, no clipping."""
        for a in ENGINES:
            for m in MODES:
                e = self.machine()
                for params in itertools.product((0, 2048, 4095), repeat=4):
                    with self.subTest(engine=a, mode=m, params=params):
                        x = self.play(e, params, algo=a, mode=m, n=1440)
                        self.assertLess(max(map(abs, x)), 32000)
                        self.assertGreater(max(map(abs, x)), 300)

    def test_macros_change_every_engine(self):
        for a in ENGINES:
            for k in (2, 3):
                with self.subTest(engine=a, knob=k):
                    lo, hi = [2048] * 4, [2048] * 4
                    lo[k], hi[k] = 0, 4095
                    self.assertNotEqual(self.play(self.machine(), lo, algo=a), self.play(self.machine(), hi, algo=a))

    def test_909_character_crushes(self):
        """PARAM2 right: fewer bits and a lower rate, so more repeated samples."""
        def repeats(p2):
            x = self.play(self.machine(), [2048, DRONE, 2048, p2], algo=E909, n=4800)[960:]
            return sum(1 for a, b in zip(x, x[1:]) if a == b) / len(x)
        self.assertGreater(repeats(4095), repeats(0) + 0.2)

    # -- tune -------------------------------------------------------------------------------
    def test_tune_raises_brightness(self):
        for a in ENGINES:
            with self.subTest(engine=a):
                b = [brightness(self.play(self.machine(), [t, DRONE, 2048, 2048], algo=a, n=4800)[480:])
                     for t in (0, 2048, 4095)]
                self.assertLess(b[0], b[1])
                self.assertLess(b[1], b[2])

    def test_trigger_note_transposes_like_tune(self):
        """Note 48 (+12) at noon is TUNE fully right (+1 octave) at note 36: the same sound
        (2048 is a hair past noon, so near-equal)."""
        a = self.play(self.machine(), [2048, 2048, 2048, 2048], algo=E808, note=48)
        b = self.play(self.machine(), [4095, 2048, 2048, 2048], algo=E808, note=36)
        c = self.play(self.machine(), [2048, 2048, 2048, 2048], algo=E808, note=36)
        ba, bb, bc = (brightness(x[480:]) for x in (a, b, c))
        self.assertLess(abs(ba / bb - 1), 0.03)
        self.assertGreater(ba / bc, 1.2, 'and brighter than note 36')

    # -- envelope ---------------------------------------------------------------------------
    def test_decay_range(self):
        """Closed and open: one exponential fall, T60 from the mode's range."""
        for a in (E808, ECR78):
            for m in (CLOSED, OPEN):
                for d in (0, 2048):
                    with self.subTest(engine=a, mode=m, decay=d):
                        x = self.play(self.machine(), [2048, d, 2048, 2048], algo=a, mode=m, n=36000)
                        self.assertLess(abs(math.log(t60(x) / t60_of_knob(d, m))), math.log(1.4), t60(x))

    def test_cymbal_falls_in_two_stages(self):
        """A quick first drop, then the tail at the T60 DECAY sets (0.6 s at the left)."""
        for a in ENGINES:
            with self.subTest(engine=a):
                x = self.play(self.machine(), [2048, 0, 2048, 2048], algo=a, mode=CYMBAL, n=72000)
                self.assertLess(abs(math.log(tail_t60(x) / 0.6)), math.log(1.5), tail_t60(x))
                e_ = env(x)
                self.assertLess(e_[20], 0.5 * max(e_), 'the first stage drops fast (by 200 ms)')

    def test_909_closed_falls_linearly_to_silence(self):
        for d in (0, 2048):
            with self.subTest(decay=d):
                x = self.play(self.machine(), [2048, d, 2048, 2048], algo=E909, mode=CLOSED, n=24000)
                end = max(i for i, v in enumerate(x) if v) / SR
                self.assertLess(abs(math.log(end / t60_of_knob(d, CLOSED))), math.log(1.3), end)

    def test_808_cymbal_is_darker_than_open(self):
        """The cymbal's low band and lower high-pass."""
        b = {m: brightness(self.play(self.machine(), [2048, DRONE, 2048, 2048], mode=m, n=4800)[480:])
             for m in (OPEN, CYMBAL)}
        self.assertLess(b[CYMBAL], 0.9 * b[OPEN])

    def test_drone_holds(self):
        for a in ENGINES:
            for m in MODES:
                with self.subTest(engine=a, mode=m):
                    e_ = env(self.play(self.machine(), [2048, DRONE, 2048, 2048], algo=a, mode=m, n=24000))
                    self.assertGreater(min(e_[5:]), 0.4 * max(e_), 'maximum DECAY holds')

    def test_silent_after_short_decay(self):
        for a in ENGINES:
            for m in (CLOSED, OPEN):
                with self.subTest(engine=a, mode=m):
                    x = self.play(self.machine(), [2048, 0, 2048, 2048], algo=a, mode=m, n=24000)
                    self.assertEqual(max(map(abs, x[-4800:])), 0)

    def test_closed_after_open_and_cymbal_chokes(self):
        for m in (OPEN, CYMBAL):
            with self.subTest(mode=m):
                e = self.machine()
                self.play(e, [2048, 3800, 2048, 2048], mode=m, n=4800)          # ringing
                x = self.play(e, [2048, 0, 2048, 2048], mode=CLOSED, n=14400)   # closed on the same voice
                self.assertEqual(max(map(abs, x[-4800:])), 0, 'the tail is cut')

    def test_retrigger_does_not_click(self):
        for a in ENGINES:
            with self.subTest(engine=a):
                e = self.machine()
                self.play(e, [2048, 3800, 2048, 2048], algo=a, n=64, trig=False)
                am = [(a, OPEN)] + [(0, 0)] * 3
                e.send_triggers([1, 0, 0, 0], am, 127, 36)
                first = stream(e, 2304)                     # a multiple of 64: nothing dropped
                e.send_triggers([1, 0, 0, 0], am, 127, 36)
                again = stream(e, 480)
                jump = lambda s: max(abs(q - p) for p, q in zip(s, s[1:]))    # noqa: E731
                # the retrigger is no steeper than a fresh hit's own attack
                self.assertLess(jump(first[-1:] + again[:160]), 1.3 * jump(first[:160]))

    def test_softer_retrigger_does_not_click(self):
        """A softer hit on a ringing hat glides to its level instead of jumping."""
        for a in ENGINES:
            with self.subTest(engine=a):
                e = self.machine()
                self.play(e, [2048, 3800, 2048, 2048], algo=a, n=64, trig=False)
                am = [(a, OPEN)] + [(0, 0)] * 3
                e.send_triggers([1, 0, 0, 0], am, 127, 36)
                first = stream(e, 2304)
                e.send_triggers([1, 0, 0, 0], am, 20, 36)
                again = stream(e, 96)
                # just after the soft hit lands (within the first block) the level is still near the
                # old one: it glides down over ~1 ms rather than dropping to 20/127 at once
                lvl = lambda s: (sum(v * v for v in s) / len(s)) ** .5    # noqa: E731
                self.assertGreater(lvl(again[32:56]), 0.5 * lvl(first[-96:]))

    def test_bad_slot_is_a_patch_error(self):
        with self.assertRaises(PatchError):
            build_patched(self.stock, ['voice_map', 'voice_zvargulis:x'], self.tmp + '/d')

    def test_velocity_is_linear(self):
        for a in ENGINES:
            with self.subTest(engine=a):
                pk = {v: max(map(abs, self.play(self.machine(), [2048, DRONE, 2048, 2048], algo=a, vel=v, n=2400)))
                      for v in (127, 64)}
                self.assertAlmostEqual(pk[64] / pk[127], 64 / 127, delta=0.03)

    def test_mute_fades_like_a_stock_slot(self):
        e = self.machine()
        self.play(e, [2048, DRONE, 2048, 2048], n=960)
        x = self.play(e, [2048, DRONE, 2048, 2048], trig=False, mute=1, n=1440)
        self.assertGreater(max(map(abs, x[:96])), 500, 'fades, not cuts')
        self.assertEqual(max(map(abs, x[720:])), 0, 'silent ~10 ms after mute')

    # -- cost -------------------------------------------------------------------------------
    def test_cpu(self):
        heaviest = {E808: [4095, DRONE, 4095, 4095], E909: [4095, DRONE, 4095, 0],
                    ECR78: [4095, DRONE, 4095, 4095]}
        for (a, params), m in itertools.product(heaviest.items(), MODES):
            with self.subTest(engine=a, mode=m):
                e = self.machine()
                self.play(e, params, algo=a, mode=m, n=960)
                base = verify.boot(self.img, self.sym)
                self.play(base, params, algo=a, mode=m, n=960)
                counts = []
                for sysm in (e, base):
                    sysm.count_insns(True)
                    sysm.insn_count = 0
                    sysm.audio(960)
                    counts.append(sysm.insn_count / 960)
                    sysm.count_insns(False)
                extra = counts[0] - counts[1]
                print(f'\nZvargulis engine {a} mode {m}: ~{extra:.0f} instructions per sample more than stock output 1')
                self.assertLess(extra, 800)
