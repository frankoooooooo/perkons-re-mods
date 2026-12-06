/* Small DSP kit for voice-map engines (M7): no libm, freestanding, -Os.
 * The maths is Zibens's (exp2f_, sin2pi, tanf_, tanh_, blep); the rest is shared by
 * Zvārgulis and Plauksta (each mod keeps its own copy, so either installs alone). */
#ifndef DSP_KIT_H
#define DSP_KIT_H
#include <stdint.h>

#define SR      48000.0f
#define PI      3.14159265f

/* switch values are 1, 0, 2 for panel positions 1, 2, 3 */
enum { POS1 = 1, POS2 = 0, POS3 = 2 };

static inline float clampf(float x, float lo, float hi)
{
    return x < lo ? lo : (x > hi ? hi : x);
}

/* piecewise-linear macro curve: a at 0, b at noon, c at 1 */
static inline float lerp3(float a, float b, float c, float m)
{
    return m < 0.5f ? a + (b - a) * 2.0f * m : b + (c - b) * (2.0f * m - 1.0f);
}

/* 2^x, |x| < 100 (Zibens's: exact for tiny exponents such as per-sample decay factors) */
static inline float exp2f_(float x)
{
    float r = x + 0.5f;
    float fi = (float)(int32_t)r;
    if (fi > r)
        fi -= 1.0f;
    float f = x - fi;
    float p = 1.0f + f * (0.69314718f + f * (0.24022651f + f * (0.05550411f + f * (0.00961813f +
              f * (0.00133336f + f * (0.00015404f + f * 0.00001525f))))));
    union { uint32_t u; float v; } e = {(uint32_t)((int32_t)fi + 127) << 23};
    return p * e.v;
}

/* sin(2*pi*p), p in [0, 1) */
static inline float sin2pi(float p)
{
    float x = p < 0.5f ? p : p - 1.0f;
    x *= 2.0f * PI;
    if (x > 0.5f * PI)
        x = PI - x;
    else if (x < -0.5f * PI)
        x = -PI - x;
    float x2 = x * x;
    return x * (1.0f - x2 * (1.0f / 6 - x2 * (1.0f / 120 - x2 * (1.0f / 5040))));
}

/* tan(x) for 0 <= x <= ~1.3 (Pade) */
static inline float tanf_(float x)
{
    float x2 = x * x;
    return x * (15.0f - x2) / (15.0f - 6.0f * x2);
}

static inline float tanh_(float x)
{
    if (x > 3.0f)
        return 1.0f;
    if (x < -3.0f)
        return -1.0f;
    float x2 = x * x;
    return x * (27.0f + x2) / (27.0f + 9.0f * x2);
}

static inline float blep(float t, float dt)
{
    if (t < dt) {
        t /= dt;
        return t + t - t * t - 1.0f;
    }
    if (t > 1.0f - dt) {
        t = (t - 1.0f) / dt;
        return t * t + t + t + 1.0f;
    }
    return 0.0f;
}

/* polyBLEP square, +-1; advances the phase */
static inline float square(float *ph, float dt)
{
    float p = *ph, q = p + 0.5f;
    if (q >= 1.0f)
        q -= 1.0f;
    float s = (p < 0.5f ? 1.0f : -1.0f) + blep(p, dt) - blep(q, dt);
    p += dt;
    *ph = p >= 1.0f ? p - 1.0f : p;
    return s;
}

/* white noise, -1..1 (xorshift32; the state must not be 0) */
static inline float noise(uint32_t *s)
{
    uint32_t x = *s;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *s = x;
    return (float)(int32_t)x * (1.0f / 2147483648.0f);
}

/* TPT state-variable filter (Simper): coefficients set at control rate */
typedef struct {
    float a1, a2, a3, k;
    float ic1, ic2;
} svf_t;

static inline void svf_set(svf_t *f, float fc, float q)
{
    float g = tanf_(PI * clampf(fc, 20.0f, 0.42f * SR) / SR);
    f->k = 1.0f / q;
    f->a1 = 1.0f / (1.0f + g * (g + f->k));
    f->a2 = g * f->a1;
    f->a3 = g * f->a2;
}

/* one sample; returns the band-pass, writes low- and high-pass if asked */
static inline float svf_bp(svf_t *f, float x, float *hp)
{
    float v3 = x - f->ic2;
    float v1 = f->a1 * f->ic1 + f->a2 * v3;
    float v2 = f->ic2 + f->a2 * f->ic1 + f->a3 * v3;
    f->ic1 = 2.0f * v1 - f->ic1;
    f->ic2 = 2.0f * v2 - f->ic2;
    if (hp)
        *hp = x - f->k * v1 - v2;
    return v1;
}

/* DECAY knob -> T60 seconds, log from lo up `oct` octaves over the knob; the top of the
 * knob doesn't decay (returns 0 = hold), as on the stock voices */
static inline float decay_t60(float d, float lo, float oct)
{
    if (d >= 0.99f)
        return 0.0f;
    return lo * exp2f_(d / 0.99f * oct);
}

/* per-sample multiplier that falls 60 dB over t60 seconds (1 = hold) */
static inline float decay_mul(float t60)
{
    return t60 > 0.0f ? exp2f_(-9.965784f / (t60 * SR)) : 1.0f;
}

#endif
