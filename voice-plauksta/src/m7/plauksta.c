/* Plauksta: hand drums (M7), a voice-map engine ("plauksta") built in an output's arena by
 * pk_pl_build(). cVoice-compatible like Zibens: the firmware's fields sit at the stock
 * offsets, the vtable has trigger, init, update, render.
 *
 *   ALGO     808 conga (decaying sine, pitch drop, noise click) / membrane (8 modes at
 *            circular-membrane ratios) / tabla (loaded head: near-harmonic modes)
 *                                                          positions 1 / 2 / 3
 *   MODE     conga: low / mid / high; membrane: bass / tone / slap; tabla: bayan / dayan /
 *            both (3 bayan + 5 dayan modes; Hand's swoop moves the bayan)  positions 1 / 2 / 3
 *   TUNE     pitch, +-1 octave; the click / strike noise follows it (higher = brighter)
 *   DECAY    30 ms .. 3 s, log; fully right holds (drone)
 *   PARAM1   Strike macro (where and how hard), PARAM2 Hand macro (damping, tension, bend)
 *   trigger note  transposes + (note - 36) semitones
 */
#include <stdint.h>
#include "fw_m7.h"
#include "dsp_kit.h"

#define NOTE_REF        36
#define LEVEL           16000.0f    /* loudest noon hit (note 36, vel 127) ~15k, like the stock engines */
#define KNEE            16000.0f
#define CEIL            28000.0f    /* knob corners saturate up to here, never hard-clip */
#define MAGIC           0x504c4b53u /* 'PLKS' */
#define T60_LO          0.03f
#define T60_OCT         6.644f      /* log2(3 s / 30 ms) */
#define NMODES          8
#define COEF_EVERY      16
#define CHOKE           96          /* samples a ringing drum is damped (or faded, on an ALGO change) before a new hit */
#define AMP_GLIDE       0.02f       /* velocity change on a ringing conga: ~1 ms */

enum { CONGA = POS1, MEMBRANE = POS2, TABLA = POS3 };
enum { LOW = POS1, MID = POS2, HIGH = POS3 };           /* MODE; MID is each engine's original sound */
enum { IDLE, ATTACK, DECAY };

/* base pitch (Hz) by engine, then MODE, both indexed by switch value (0 = MID, 1 = LOW, 2 = HIGH) */
static const float BASE_HZ[3][3] = {
    {180.0f, 120.0f, 180.0f},   /* membrane: tone, bass, slap */
    {250.0f, 165.0f, 370.0f},   /* conga: mid, low (tumba), high (quinto) */
    {290.0f, 110.0f, 290.0f},   /* tabla: dayan, bayan, both (dayan's pitch; the bayan is below) */
};
/* ideal circular membrane, (0,1) (1,1) (2,1) (0,2) (3,1) (1,2) (4,1) (2,2) */
static const float R_MEMB[NMODES] = {1.00f, 1.59f, 2.14f, 2.30f, 2.65f, 2.92f, 3.16f, 3.50f};
static const float A_CENTRE[NMODES] = {1.0f, 0.45f, 0.25f, 0.2f, 0.12f, 0.08f, 0.06f, 0.04f};
static const float A_EDGE[NMODES] = {0.35f, 0.8f, 0.7f, 0.75f, 0.65f, 0.6f, 0.55f, 0.5f};
static const float K_MEMB[NMODES] = {1.000f, 0.690f, 0.544f, 0.514f, 0.459f, 0.424f, 0.398f, 0.367f};    /* decay scale: ratio^-0.8 */
/* loaded tabla head: near-harmonic */
static const float R_TABLA[NMODES] = {1.0f, 2.0f, 3.01f, 4.03f, 5.05f};
static const float A_SOFT[NMODES] = {1.0f, 0.25f, 0.08f, 0.03f, 0.01f};
static const float A_SHARP[NMODES] = {1.0f, 0.8f, 0.65f, 0.5f, 0.4f};
static const float K_TABLA[NMODES] = {1.000f, 0.707f, 0.576f, 0.498f, 0.445f};    /* ratio^-0.5: the harmonics ring on */
/* bayan: the bass drum, fewer and less harmonic partials */
static const float R_BAYAN[3] = {1.0f, 1.52f, 2.3f};
static const float A_BAYAN[3] = {1.0f, 0.35f, 0.15f};
static const float K_BAYAN[3] = {1.000f, 0.746f, 0.558f};    /* ratio^-0.7 */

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
    float hz;                           /* fundamental (TUNE and note) */
    float amp, amp_s;                   /* velocity scale; the conga's, glided */
    /* conga */
    float phase, env, att, dec, penv, pdec, drop, click, cenv, cdec;
    /* modal */
    float y1[NMODES], y2[NMODES], c[NMODES], r2[NMODES], g[NMODES], r[NMODES], a[NMODES];
    float fr[NMODES], gm[NMODES];       /* each mode: frequency / hz, and whether it glides (0, 1) */
    float dk[NMODES];                   /* each mode: decay scale */
    int32_t nmodes;
    float gstart, gend, genv, gdec;     /* pitch glide: from gstart to gend as genv falls 1 -> 0 */
    float xenv, xdec, xgain, imp;       /* strike: noise burst and impulse */
    float outg;                         /* output gain: a harder strike is louder, but not 2.5x */
    int32_t choke, coef_age, idle_age;
    int32_t stage, engine, want, md;   /* want: ALGO; engine follows when silent or at a hit */
    int32_t fade;                       /* samples left fading the old engine out before the hit */
    uint32_t rng;
    svf_t nf;                           /* click / strike noise band-pass, follows TUNE */
} pl_t;

_Static_assert(__builtin_offsetof(pl_t, algo) == OFF_cVoice_algo, "algo");
_Static_assert(__builtin_offsetof(pl_t, mode) == OFF_cVoice_mode, "mode");
_Static_assert(__builtin_offsetof(pl_t, velocity) == OFF_cVoice_velocity, "velocity");
_Static_assert(__builtin_offsetof(pl_t, note) == OFF_cVoice_accent, "note (accent)");
_Static_assert(__builtin_offsetof(pl_t, param) == OFF_cVoice_param_ptrs, "param pointers");
_Static_assert(__builtin_offsetof(pl_t, mute) == OFF_cVoice_mute, "mute");
_Static_assert(__builtin_offsetof(pl_t, gain) == OFF_cVoice_gain, "gain");
_Static_assert(sizeof(pl_t) <= 0x4000, "fits a voice-map arena");

static inline float knob(const pl_t *z, int k)
{
    return clampf((float)*z->param[k] * (1.0f / 4095.0f), 0.0f, 1.0f);
}

/* resonator coefficients for the current glide position */
static void modal_coefs(pl_t *z)
{
    float gl = z->gend + (z->gstart - z->gend) * z->genv;
    for (int i = 0; i < z->nmodes; i++) {
        float w = z->hz * z->fr[i] * (1.0f + (gl - 1.0f) * z->gm[i]) / SR;     /* cycles per sample */
        if (w > 0.45f) {                                    /* above Nyquist's reach: silent */
            z->c[i] = z->r2[i] = z->g[i] = 0.0f;
            continue;
        }
        float sh = sin2pi(0.5f * w);                        /* cos = 1 - 2 sin^2(w/2): exact at low w */
        z->c[i] = 2.0f * z->r[i] * (1.0f - 2.0f * sh * sh);
        z->r2[i] = z->r[i] * z->r[i];
        z->g[i] = z->a[i] * sin2pi(w);                     /* impulse response peak = a[i] */
    }
}

/* ---- control (per block) ------------------------------------------------------------ */

static void update(cVoice *v)
{
    pl_t *z = (pl_t *)v;
    if (z->magic != MAGIC)
        return;
    int note = z->note ? z->note : NOTE_REF;
    float tr = exp2f_(2.0f * knob(z, 0) - 1.0f + (float)(note - NOTE_REF) * (1.0f / 12.0f));
    float s = knob(z, 2), h = knob(z, 3);
    float t60 = decay_t60(knob(z, 1), T60_LO, T60_OCT);
    z->want = z->algo == CONGA ? CONGA : (z->algo == TABLA ? TABLA : MEMBRANE);
    if (z->stage == IDLE && !z->fade)                       /* a ringing drum keeps its engine until the next hit */
        z->engine = z->want;
    z->md = z->mode == LOW ? LOW : (z->mode == HIGH ? HIGH : MID);
    z->hz = BASE_HZ[z->engine][z->md] * tr;

    if (z->engine == CONGA) {           /* tumba: longer body, deeper drop; quinto: shorter, more click */
        float bk = z->md == LOW ? 1.5f : (z->md == HIGH ? 0.6f : 1.0f);
        float body = t60 > 0.0f ? bk * t60 * exp2f_(-3.6f * h) : 0.0f;    /* palm mute (drone wins) */
        z->dec = decay_mul(body);
        z->drop = (0.05f + 0.55f * s * s) * (z->md == LOW ? 1.4f : 1.0f);  /* pitch drop at the start */
        z->pdec = decay_mul(0.03f);
        z->click = 0.8f * s * s + (z->md == HIGH ? 0.25f : 0.0f);          /* none at the left (mid, low) */
        z->cdec = decay_mul(0.008f);
        z->att = 1.0f - exp2f_(-2.5849625f / ((0.002f - 0.0018f * s) * SR));
        svf_set(&z->nf, 2500.0f * tr, 1.2f);
        return;
    }

    float damp;                                             /* Hand: damping */
    if (z->engine == MEMBRANE) {        /* bass: fundamental up; slap: upper modes and noise up, short fundamental */
        float fg = z->md == LOW ? 1.6f : (z->md == HIGH ? 0.4f : 1.0f);
        float ug = z->md == LOW ? 0.5f : (z->md == HIGH ? 1.3f : 1.0f);
        z->nmodes = NMODES;
        for (int i = 0; i < NMODES; i++) {
            z->a[i] = (A_CENTRE[i] + (A_EDGE[i] - A_CENTRE[i]) * s) * (i ? ug : fg);   /* centre .. edge */
            z->fr[i] = R_MEMB[i];
            z->gm[i] = 1.0f;
            z->dk[i] = K_MEMB[i];
        }
        if (z->md == HIGH)
            z->dk[0] = 0.25f;
        z->xgain = (0.05f + 0.55f * s) * (z->md == LOW ? 0.5f : 1.0f) + (z->md == HIGH ? 0.3f : 0.0f);
        z->xdec = decay_mul((0.003f - 0.0022f * s) * (z->md == HIGH ? 0.6f : 1.0f));
        float loose = clampf(1.0f - 2.0f * h, 0.0f, 1.0f);              /* falls ~1 semitone */
        z->gstart = exp2f_(loose * (1.0f / 12.0f));
        z->gend = 1.0f;
        z->gdec = decay_mul(0.25f);
        damp = clampf(2.0f * h - 1.0f, 0.0f, 1.0f);
        z->outg = 0.45f / (1.0f + 0.8f * s) * (z->md == LOW ? 1.3f : 1.0f);
    } else {
        int n = 0;
        if (z->md != MID) {                                 /* the bayan (bayan, both) */
            float rel = z->md == HIGH ? 110.0f / 290.0f : 1.0f;
            for (int i = 0; i < 3; i++, n++) {
                z->a[n] = A_BAYAN[i] * (0.6f + 0.4f * s) * (z->md == HIGH ? 1.0f : 1.6f);
                z->fr[n] = R_BAYAN[i] * rel;
                z->gm[n] = 1.0f;
                z->dk[n] = K_BAYAN[i];
            }
        }
        if (z->md != LOW) {                                 /* the dayan (dayan, both) */
            for (int i = 0; i < 5; i++, n++) {
                z->a[n] = (A_SOFT[i] + (A_SHARP[i] - A_SOFT[i]) * s) * (z->md == HIGH ? 0.7f : 1.0f);
                z->fr[n] = R_TABLA[i];
                z->gm[n] = z->md == HIGH ? 0.0f : 1.0f;     /* in "both" only the bayan swoops */
                z->dk[n] = K_TABLA[i];
            }
        }
        z->nmodes = n;
        for (; n < NMODES; n++)                             /* modes MODE just dropped: silent if it returns */
            z->y1[n] = z->y2[n] = 0.0f;
        z->xgain = 0.03f + 0.5f * s;
        z->xdec = decay_mul(0.002f - 0.0014f * s);
        z->gstart = 1.0f;                                   /* the talking-drum swoop: up to +7 semitones */
        z->gend = exp2f_(h * (7.0f / 12.0f));
        z->gdec = decay_mul(0.4f);
        damp = h;
        z->outg = 0.75f / (1.0f + 0.5f * s);
    }
    float body = t60 * exp2f_(-4.0f * damp);
    for (int i = 0; i < z->nmodes; i++)
        z->r[i] = decay_mul(body * z->dk[i]);               /* body 0 (drone): every mode holds */
    svf_set(&z->nf, z->hz * 8.0f, 0.9f);
    modal_coefs(z);
}

/* the hit: on the new engine if ALGO changed (the old one has faded out by now) */
static void start(pl_t *z)
{
    if (z->want != z->engine) {
        z->engine = z->want;
        z->stage = IDLE;
        z->env = 0.0f;
        update((cVoice *)z);
    }
    if (z->stage == IDLE) {                                 /* nothing left ringing from another engine */
        for (int i = 0; i < NMODES; i++)
            z->y1[i] = z->y2[i] = 0.0f;
        z->amp_s = z->amp;
    }
    if (z->engine == CONGA) {
        z->penv = 1.0f;                                     /* phase runs on: no click */
        z->cenv = 1.0f;
        z->stage = ATTACK;                                  /* from the current level */
        return;
    }
    z->choke = z->stage == IDLE ? 0 : CHOKE;                /* damp the ringing head first */
    z->stage = ATTACK;                                      /* the strike is pending */
    z->genv = 1.0f;
    z->coef_age = 0;
}

static void trigger(cVoice *v)
{
    pl_t *z = (pl_t *)v;
    if (z->magic != MAGIC)
        return;
    z->amp = (float)z->velocity * (1.0f / 127.0f);
    if (z->fade)                                            /* already fading: this hit plays after it */
        return;
    if (z->want != z->engine && z->stage != IDLE) {         /* ALGO changed while ringing: fade, then hit */
        z->fade = CHOKE;
        return;
    }
    start(z);
}

static void init(cVoice *v)
{
    pl_t *z = (pl_t *)v;
    z->magic = MAGIC;
    z->stage = IDLE;
    z->amp = 1.0f;
    if (!z->rng)
        z->rng = 0x2545f491u;
    update(v);
}

/* ---- audio (per sample) ---------------------------------------------------------------- */

static float conga(pl_t *z)
{
    if (z->stage == ATTACK) {
        z->env += (1.2f - z->env) * z->att;
        if (z->env >= 1.0f) {
            z->env = 1.0f;
            z->stage = DECAY;
        }
    } else {
        z->env *= z->dec;
    }
    z->penv *= z->pdec;
    z->cenv *= z->cdec;
    float y = z->env * sin2pi(z->phase) + z->click * z->cenv * svf_bp(&z->nf, noise(&z->rng), 0);
    z->phase += clampf(z->hz * (1.0f + z->drop * z->penv), 8.0f, 12000.0f) / SR;
    if (z->phase >= 1.0f)
        z->phase -= 1.0f;
    if (z->stage == DECAY && z->env < 1e-5f && z->cenv < 1e-5f) {
        z->env = 0.0f;
        z->stage = IDLE;
    }
    return 0.9f * y;
}

static float modal(pl_t *z)
{
    float x = 0.0f, damp = 1.0f;
    if (z->choke > 0) {
        z->choke--;
        damp = 0.95f;                                       /* ~-43 dB over the 2 ms choke */
    } else if (z->stage == ATTACK) {                        /* strike now */
        z->stage = DECAY;
        z->imp = 1.0f;
        z->xenv = 1.0f;
        z->idle_age = 0;
    }
    if (z->xenv > 1e-4f) {
        x = z->imp + z->xgain * z->xenv * svf_bp(&z->nf, noise(&z->rng), 0);
        x *= z->amp;
        z->imp = 0.0f;
        z->xenv *= z->xdec;
    }
    if (z->genv > 1e-3f) {                                  /* gliding: coefficients follow */
        z->genv *= z->gdec;
        if (z->coef_age-- <= 0) {
            z->coef_age = COEF_EVERY - 1;
            modal_coefs(z);
        }
    }
    float y = 0.0f, mag = 0.0f;
    for (int i = 0; i < z->nmodes; i++) {
        float yn = z->c[i] * z->y1[i] - z->r2[i] * z->y2[i] + z->g[i] * x;
        z->y2[i] = z->y1[i] * damp;
        z->y1[i] = yn * damp;
        y += yn;
        mag += yn < 0.0f ? -yn : yn;
    }
    if (++z->idle_age >= 480) {                             /* every 10 ms: rung out? */
        z->idle_age = 0;
        if (mag < 1e-5f && z->xenv <= 1e-4f && z->stage == DECAY && z->choke == 0) {
            for (int i = 0; i < NMODES; i++)
                z->y1[i] = z->y2[i] = 0.0f;
            z->stage = IDLE;
        }
    }
    return z->outg * y;
}

static int16_t render(cVoice *v)
{
    pl_t *z = (pl_t *)v;
    fw_tick_mute_fade(v);
    if (z->magic != MAGIC)
        return 0;
    if (z->fade > 0 && (z->stage == IDLE || --z->fade == 0)) {
        z->fade = 0;
        start(z);
    }
    if (z->stage == IDLE)
        return 0;
    float y;
    if (z->engine == CONGA) {
        z->amp_s += (z->amp - z->amp_s) * AMP_GLIDE;
        y = z->amp_s * conga(z);
    } else {
        y = modal(z);
    }
    if (z->fade > 0)
        y *= (float)z->fade * (1.0f / CHOKE);
    float out = y * LEVEL;
    if (out > KNEE || out < -KNEE)                          /* soft above the knee, linear below */
        out = out > 0.0f ? KNEE + (CEIL - KNEE) * tanh_((out - KNEE) * (1.0f / (CEIL - KNEE)))
                         : -KNEE - (CEIL - KNEE) * tanh_((-out - KNEE) * (1.0f / (CEIL - KNEE)));
    return (int16_t)(((int32_t)out * z->gain) >> 16);
}

/* ---- vtable and construction --------------------------------------------------------- */

static const char pl_name[] = "9cPlauksta";
static const struct { const void *vptr; const char *name; } pl_typeinfo = {0, pl_name};
static const struct {
    const void *typeinfo;
    cVoice_vtbl vtbl;
} pl_vtable = {&pl_typeinfo, {trigger, init, update, render}};

void pk_pl_build(uint8_t *obj, unsigned out)
{
    for (unsigned i = 0; i < sizeof(pl_t); i++)
        obj[i] = 0;
    pl_t *z = (pl_t *)obj;
    z->vtbl = &pl_vtable.vtbl;
    for (int k = 0; k < 4; k++)
        z->param[k] = &FW_PARAMS[out][k];
    z->note = NOTE_REF;
    z->rng = 0x2545f491u + out * 0x6d2b79f5u;              /* each output its own noise */
    init((cVoice *)z);
}
