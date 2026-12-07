/* Zvārgulis: circuit-modelled hi-hats (M7), a voice-map engine ("zvargulis") built in an
 * output's arena by pk_zv_build(). cVoice-compatible like Zibens: the firmware's fields
 * sit at the stock offsets, the vtable has trigger, init, update, render.
 *
 *   ALGO     808 (six squares, two band-passes) / 909 (ring-modulated metal, crushed to
 *            6 bits) / CR-78 (tuned noise)                   positions 1 / 2 / 3
 *   MODE     closed / open / cymbal                         positions 1 / 2 / 3
 *   TUNE     moves the whole metal cluster (oscillators and filters), +-1 octave
 *   DECAY    closed 15-300 ms, open 120 ms-2.5 s, cymbal 0.6-8 s, log; fully right holds
 *            (drone). Cymbals (and the 909's open hat) fall in two stages: a quick drop,
 *            then the long tail DECAY sets.
 *   PARAM1   Metal macro, PARAM2 Character macro; noon is the authentic sound
 *   trigger note  transposes + (note - 36) semitones
 */
#include <stdint.h>
#include "fw_m7.h"
#include "dsp_kit.h"

#define NOTE_REF        36
#define LEVEL           12800.0f    /* loudest noon hit (note 36, vel 127) ~15k, like the stock engines */
#define KNEE            16000.0f
#define CEIL            28000.0f    /* knob corners saturate up to here, never hard-clip */
#define MAGIC           0x5a56524cu /* 'ZVRL' */
#define AMP_GLIDE       0.02f       /* velocity change on a ringing hat: ~1 ms */
enum { E808 = POS1, E909 = POS2, ECR78 = POS3 };
enum { CLOSED = POS1, OPEN = POS2, CYMBAL = POS3 };
enum { IDLE, ATTACK, DECAY };

/* a brighter retuned set for the 909 model */
/* 808: ~205.3, 304.4, 369.6, 522.7, 540, 800 Hz, as log2(f / 400 Hz), so Metal can spread them */
static const float L808[6] = {-0.9625f, -0.3937f, -0.1138f, 0.3860f, 0.4329f, 1.0f};
static const float F909[6] = {263.0f, 400.0f, 421.0f, 588.0f, 845.0f, 1014.0f};
static const float FBEAT[2] = {3150.0f, 3260.0f};  /* CR-78 "metallic beat" pair */

typedef struct {
    const cVoice_vtbl *vtbl;            /* +0x00 */
    uint8_t algo, mode, velocity, note; /* +0x04 .. +0x07 (written by the firmware) */
    uint32_t magic;                     /* +0x08 */
    int32_t *param[4];                  /* +0x0c TUNE, DECAY, PARAM1, PARAM2 */
    uint8_t base_pad[0xb8 - 0x1c];
    uint8_t mute;                       /* +0xb8 (written by the firmware) */
    uint8_t pad[3];
    int32_t gain;                       /* +0xbc mute fade */
    /* ---- ours ---- */
    float ph[6], inc[6];                /* oscillators */
    float env, att, dec, lin;           /* envelope: attack coef, exp multiplier, 909 linear step */
    float knee, dec1;                   /* two-stage fall: dec1 (or lin) above knee, dec below */
    float amp, amp_s;                   /* velocity scale (with the CR-78's scatter); glided */
    float tick, tick_dec, click, drive; /* 808 Character: click transient, VCA drive */
    float lo_gain, ring, nz, pre;       /* 808 low band; 909 ring-mod, noise, pre-crush gain */
    float levels, crush_inc, crush_ph, held;    /* 909 quantizer and sample-rate reducer */
    float beat, smooth, sgain, ns, scatter;     /* CR-78 beat level, noise smoothing and its gain, scatter */
    int32_t pend;                       /* CR-78 scatter: samples before the hit starts */
    int32_t stage, engine, md;
    uint32_t rng;
    svf_t bp1, bp2, hp;
} zv_t;

_Static_assert(__builtin_offsetof(zv_t, algo) == OFF_cVoice_algo, "algo");
_Static_assert(__builtin_offsetof(zv_t, mode) == OFF_cVoice_mode, "mode");
_Static_assert(__builtin_offsetof(zv_t, velocity) == OFF_cVoice_velocity, "velocity");
_Static_assert(__builtin_offsetof(zv_t, note) == OFF_cVoice_accent, "note (accent)");
_Static_assert(__builtin_offsetof(zv_t, param) == OFF_cVoice_param_ptrs, "param pointers");
_Static_assert(__builtin_offsetof(zv_t, mute) == OFF_cVoice_mute, "mute");
_Static_assert(__builtin_offsetof(zv_t, gain) == OFF_cVoice_gain, "gain");
_Static_assert(sizeof(zv_t) <= 0x4000, "fits a voice-map arena");

static inline float knob(const zv_t *z, int k)
{
    return clampf((float)*z->param[k] * (1.0f / 4095.0f), 0.0f, 1.0f);
}

/* ---- control (per block) ------------------------------------------------------------ */

static void update(cVoice *v)
{
    zv_t *z = (zv_t *)v;
    if (z->magic != MAGIC)
        return;
    int note = z->note ? z->note : NOTE_REF;
    /* TUNE and the trigger note move the whole cluster: pitch and brightness together */
    float tr = exp2f_(2.0f * knob(z, 0) - 1.0f + (float)(note - NOTE_REF) * (1.0f / 12.0f));
    float m = knob(z, 2), c = knob(z, 3);
    z->engine = z->algo == E808 ? E808 : (z->algo == ECR78 ? ECR78 : E909);
    z->md = z->mode == CLOSED ? CLOSED : (z->mode == CYMBAL ? CYMBAL : OPEN);
    float d = knob(z, 1);
    float t60 = z->md == CLOSED ? decay_t60(d, 0.015f, 4.322f) :        /* 15-300 ms */
                z->md == OPEN ? decay_t60(d, 0.12f, 4.381f) :           /* 120 ms-2.5 s */
                decay_t60(d, 0.6f, 3.737f);                             /* 0.6-8 s */
    int two = z->md == CYMBAL || (z->engine == E909 && z->md == OPEN);
    z->knee = two ? 0.35f : 0.0f;
    z->dec = decay_mul(t60);
    z->dec1 = two ? decay_mul(0.12f * t60) : z->dec;                    /* the quick first drop */
    z->lin = t60 > 0.0f ? (1.0f - z->knee) / ((two ? 0.25f : 1.0f) * t60 * SR) : 0.0f;
    float cym = z->md == CYMBAL ? 1.0f : 0.0f;
    float ta = 0.0003f;

    if (z->engine == E808) {
        float spread = lerp3(0.45f, 1.0f, 1.4f, m);         /* oscillators pulled together .. spread */
        float sh = exp2f_(lerp3(-1.0f, 0.0f, 0.5f, m));     /* band-passes down an octave .. up */
        for (int i = 0; i < 6; i++)
            z->inc[i] = clampf(400.0f * exp2f_(spread * L808[i]) * tr, 20.0f, 9000.0f) / SR;
        svf_set(&z->bp1, 3440.0f * sh * tr, 1.5f);
        svf_set(&z->bp2, 7100.0f * sh * tr, 2.0f);
        svf_set(&z->hp, clampf(lerp3(2500.0f, 5500.0f, 9000.0f, m) * tr * (1.0f - 0.5f * cym), 20.0f, 12000.0f), 0.7f);
        z->lo_gain = 0.25f + 0.75f * cym;                   /* the cymbal's low band */
        ta = 0.001f * lerp3(3.0f, 0.3f, 0.05f, c);           /* soft .. sharp attack */
        float hard = clampf(2.0f * c - 1.0f, 0.0f, 1.0f);
        z->click = 1.5f * hard;                              /* the exponential "tick" */
        z->tick_dec = decay_mul(0.012f);
        z->drive = 1.0f + 3.0f * hard;
    } else if (z->engine == E909) {
        for (int i = 0; i < 6; i++)
            z->inc[i] = clampf(F909[i] * tr, 20.0f, 9000.0f) / SR;
        z->ring = clampf(lerp3(0.15f, 0.6f, 1.0f, m) + 0.2f * cym, 0.0f, 1.0f);
        z->nz = lerp3(0.7f, 0.3f, 0.1f, m);
        svf_set(&z->bp1, 9000.0f * exp2f_(lerp3(-0.3f, 0.0f, 0.3f, m) + 0.25f * cym) * tr,
                lerp3(0.8f, 1.5f, 4.0f, m) * (1.0f - 0.4f * cym));             /* ride: brighter, wider */
        svf_set(&z->hp, 6000.0f * tr, 0.7f);
        z->levels = exp2f_(lerp3(12.0f, 6.0f, 4.0f, c) - 1.0f);
        z->crush_inc = lerp3(32000.0f, 31250.0f, 11025.0f, c) / SR;
        z->pre = 1.2f;
    } else {
        z->inc[0] = clampf(FBEAT[0] * tr, 20.0f, 9000.0f) / SR;
        z->inc[1] = clampf(FBEAT[1] * tr, 20.0f, 9000.0f) / SR;
        z->beat = 0.5f * clampf(2.0f * m - 1.0f, 0.0f, 1.0f) + 0.15f * cym;
        svf_set(&z->bp1, lerp3(4000.0f, 8000.0f, 11000.0f, m) * tr,
                lerp3(0.7f, 2.5f, 6.0f, m) * (1.0f - 0.6f * cym));             /* cymbal: wider noise */
        svf_set(&z->hp, 4000.0f * tr, 0.7f);
        z->smooth = lerp3(0.25f, 1.0f, 1.0f, c);            /* left: smoothed noise */
        z->sgain = lerp3(2.4f, 1.0f, 1.0f, c) * (1.0f - 0.3f * cym);   /* its level back (measured) */
        z->scatter = clampf(2.0f * c - 1.0f, 0.0f, 1.0f);
    }
    z->att = 1.0f - exp2f_(-2.5849625f / (ta * SR));        /* reach 1 of 1.2 in ta */
}

static void trigger(cVoice *v)
{
    zv_t *z = (zv_t *)v;
    if (z->magic != MAGIC)
        return;
    z->amp = (float)z->velocity * (1.0f / 127.0f);
    z->pend = 0;
    if (z->engine == ECR78 && z->scatter > 0.0f) {          /* grain scatter: +-2 ms, +-3 dB */
        z->pend = (int32_t)((noise(&z->rng) + 1.0f) * z->scatter * 96.0f);
        z->amp *= exp2f_(0.5f * z->scatter * noise(&z->rng));
    }
    if (z->stage == IDLE)                                   /* silent: no glide needed */
        z->amp_s = z->amp;
    z->tick = 1.0f;
    /* from the current level, oscillators running: no click; a short DECAY chokes the tail */
    z->stage = ATTACK;
}

static void init(cVoice *v)
{
    zv_t *z = (zv_t *)v;
    z->magic = MAGIC;
    z->stage = IDLE;
    z->amp = 1.0f;
    if (!z->rng)
        z->rng = 0x9e3779b9u;
    for (int i = 0; i < 6; i++)
        z->ph[i] = (float)i * 0.1618f;                      /* spread, so the first hit isn't a spike */
    update(v);
}

/* ---- audio (per sample) ---------------------------------------------------------------- */

static float metal808(zv_t *z)
{
    float s = 0.0f, hp;
    for (int i = 0; i < 6; i++)
        s += square(&z->ph[i], z->inc[i]);
    s *= 1.0f / 6.0f;
    float y = svf_bp(&z->bp2, s, 0) + z->lo_gain * svf_bp(&z->bp1, s, 0);
    svf_bp(&z->hp, y, &hp);
    z->tick *= z->tick_dec;
    return 3.5f * hp + z->click * z->tick * s;
}

static float metal909(zv_t *z)
{
    float s[6], hp;
    for (int i = 0; i < 6; i++)
        s[i] = square(&z->ph[i], z->inc[i]);
    float plain = (s[0] + s[1] + s[2] + s[3] + s[4] + s[5]) * (1.0f / 6.0f);
    float ring = (s[0] * s[1] + s[2] * s[3] + s[4] * s[5]) * (1.0f / 3.0f);
    float x = plain + (ring - plain) * z->ring + z->nz * noise(&z->rng);
    svf_bp(&z->hp, svf_bp(&z->bp1, x, 0), &hp);
    z->crush_ph += z->crush_inc;                            /* sample-rate reducer, after the filters */
    if (z->crush_ph >= 1.0f) {
        z->crush_ph -= 1.0f;
        float q = clampf(hp * z->pre, -1.0f, 1.0f) * z->levels;
        z->held = (float)(int32_t)(q + (q < 0.0f ? -0.5f : 0.5f)) / z->levels;    /* 6-bit-ish */
    }
    return 1.6f * z->held;
}

static float noise78(zv_t *z)
{
    float hp, n = noise(&z->rng);
    z->ns += (n - z->ns) * z->smooth;
    float x = z->ns * z->sgain;
    if (z->beat > 0.0f)
        x += z->beat * (square(&z->ph[0], z->inc[0]) + square(&z->ph[1], z->inc[1]));
    x = z->bp1.k * svf_bp(&z->bp1, x, 0);                  /* unity gain at the centre, any Q */
    svf_bp(&z->hp, x, &hp);
    return 2.0f * hp;
}

static int16_t render(cVoice *v)
{
    zv_t *z = (zv_t *)v;
    fw_tick_mute_fade(v);
    if (z->magic != MAGIC || z->stage == IDLE)
        return 0;

    if (z->pend > 0) {
        z->pend--;                                          /* scattered hit: the old tail rings on */
    } else if (z->stage == ATTACK) {
        z->env += (1.2f - z->env) * z->att;
        if (z->env >= 1.0f) {
            z->env = 1.0f;
            z->stage = DECAY;
        }
    } else if (z->env > z->knee) {
        if (z->engine == E909)
            z->env -= z->lin;                               /* the 909's near-linear fall */
        else
            z->env *= z->dec1;
    } else {
        z->env *= z->dec;                                   /* the tail */
    }
    if (z->stage == DECAY && z->env < 1e-5f) {
        z->env = 0.0f;
        z->stage = IDLE;
        return 0;
    }

    float y = z->engine == E808 ? metal808(z) : (z->engine == E909 ? metal909(z) : noise78(z));
    y *= z->env;
    if (z->engine == E808)
        y = tanh_(z->drive * y) / tanh_(z->drive);          /* drive inside the VCA */
    z->amp_s += (z->amp - z->amp_s) * AMP_GLIDE;
    float out = y * z->amp_s * LEVEL;
    if (out > KNEE || out < -KNEE)                          /* soft above the knee, linear below */
        out = out > 0.0f ? KNEE + (CEIL - KNEE) * tanh_((out - KNEE) * (1.0f / (CEIL - KNEE)))
                         : -KNEE - (CEIL - KNEE) * tanh_((-out - KNEE) * (1.0f / (CEIL - KNEE)));
    return (int16_t)(((int32_t)out * z->gain) >> 16);
}

/* ---- vtable and construction --------------------------------------------------------- */

static const char zv_name[] = "10cZvargulis";
static const struct { const void *vptr; const char *name; } zv_typeinfo = {0, zv_name};
static const struct {
    const void *typeinfo;
    cVoice_vtbl vtbl;
} zv_vtable = {&zv_typeinfo, {trigger, init, update, render}};

void pk_zv_build(uint8_t *obj, unsigned out)
{
    for (unsigned i = 0; i < sizeof(zv_t); i++)
        obj[i] = 0;
    zv_t *z = (zv_t *)obj;
    z->vtbl = &zv_vtable.vtbl;
    for (int k = 0; k < 4; k++)
        z->param[k] = &FW_PARAMS[out][k];
    z->note = NOTE_REF;
    z->rng = 0x9e3779b9u + out * 0x6d2b79f5u;              /* each output its own noise */
    init((cVoice *)z);
}
