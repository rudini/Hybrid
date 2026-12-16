"""Synthesizes a simple soundtrack (24 s) for the reel: drone in the fear part, whooshes, hits, warm pad for Veilo."""
import numpy as np, wave, sys
SR = 48000; DUR = 24.0
t = np.arange(int(SR * DUR)) / SR
out = np.zeros_like(t)
rng = np.random.default_rng(7)

def env(a, b, fi=0.3, fo=0.5):
    e = np.clip((t - a) / fi, 0, 1) * np.clip((b - t) / fo, 0, 1)
    return e * ((t >= a) & (t <= b))

def hit(at, f0=55, dur=1.2, gain=0.9):
    m = t >= at; x = t[m] - at
    f = f0 * (1 + 2.5 * np.exp(-x * 18))
    out[m] += gain * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-x / (dur / 4))

def whoosh(at, dur=1.0, gain=0.25, bright=0.6):
    n = int(dur * SR); i = int(at * SR)
    x = np.arange(n) / n
    noise = rng.standard_normal(n)
    # one-pole lowpass with sweeping cutoff
    y = np.zeros(n); a = 0.02 + bright * 0.25 * np.sin(np.pi * x)
    for k in range(1, n): y[k] = y[k-1] + a[k] * (noise[k] - y[k-1])
    out[i:i+n] += gain * y * np.sin(np.pi * x) ** 2 * 4

def chime(at, freqs, gain=0.12, dec=1.5):
    m = t >= at; x = t[m] - at
    for f in freqs:
        out[m] += gain * np.sin(2 * np.pi * f * x) * np.exp(-x / dec) * np.minimum(1, x * 200)

# Scene 1: hit on "Stopp", tick for second line
hit(0.05, 50, 1.6, 0.9)
# Fear drone 3–11 s
dr = env(3.0, 11.0, 1.0, 0.15)
trem = 0.75 + 0.25 * np.sin(2 * np.pi * 5.5 * t * np.clip((t - 6) / 4, 0.2, 1))
out += dr * trem * (0.22 * np.sin(2*np.pi*55*t) + 0.12 * np.sin(2*np.pi*58.3*t) + 0.06 * np.sin(2*np.pi*110.5*t))
heartbeat = [7.6, 7.9, 8.7, 9.0, 9.8, 10.1]
for h in heartbeat: hit(h, 45, 0.5, 0.55)
for i in range(4): whoosh(4.4 + i * 0.35, 1.2, 0.22, 0.7)
hit(7.5, 40, 2.0, 0.8)
# Transition at 11: riser 10.2–10.95 then bright chime
rs = env(10.2, 10.95, 0.7, 0.05); out += rs * 0.08 * rng.standard_normal(len(t)) * np.clip((t - 10.2) / 0.75, 0, 1)
chime(11.0, [880, 1318.5, 1760], 0.10, 1.4)
# Warm pad 11–24 (A major add9)
pad = env(11.0, 24.0, 1.5, 1.8)
for f, g in [(110, .10), (220, .07), (277.18, .05), (329.63, .05), (493.88, .025)]:
    out += pad * g * np.sin(2*np.pi*f*t + 0.3*np.sin(2*np.pi*0.2*t))
# blackout bars: soft clicks
for i in range(4): chime(12.6 + i * 0.22, [1200], 0.06, 0.05)
for i in range(4): whoosh(14.0 + i * 0.3, 1.0, 0.10, 0.9)
# placeholders replaced by real values
chime(17.8, [1318.5, 1975.5], 0.08, 0.6); chime(18.25, [1567.98, 2349.3], 0.08, 0.6)
# logo
chime(20.4, [440, 554.37, 659.25, 880], 0.09, 2.5); hit(20.4, 60, 1.5, 0.4)

out = np.tanh(out * 1.1) * 0.85
out *= np.clip((DUR - t) / 0.6, 0, 1)
pcm = (out * 32767).astype(np.int16)
with wave.open(sys.argv[1], 'wb') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
