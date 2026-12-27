#!/usr/bin/env python3
"""Generate CatCall's original 14-track demo library (no recorded samples).

Usage:
    python tools/generate_demo_sounds.py [OUTPUT_DIR]

Four short attention sounds plus ten gentle long/play tracks. The generator
needs numpy + scipy and takes roughly 1–2 minutes on an ARM single-board computer.
"""
import math
import os
import sys
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile
from scipy.ndimage import minimum_filter1d, uniform_filter1d

SR = 44100
TAU = 2.0 * math.pi
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else
           os.environ.get('CATCALL_SOUNDS_DIR') or
           Path(__file__).resolve().parent.parent / 'sounds')


def unit(x):
    x = np.asarray(x, dtype=np.float64)
    return x / (math.sqrt(float(np.mean(x * x))) + 1e-12)


def bandpass(x, lo, hi, order=2):
    sos = signal.butter(order, [lo, hi], btype='bandpass', fs=SR, output='sos')
    return signal.sosfilt(sos, x)


def lowpass(x, hi, order=2):
    sos = signal.butter(order, hi, btype='lowpass', fs=SR, output='sos')
    return signal.sosfilt(sos, x)


def edges(x, fade_in=1.0, fade_out=2.0):
    n = len(x)
    ni = min(int(fade_in * SR), n // 2)
    no = min(int(fade_out * SR), n // 2)
    if ni:
        x[:ni] *= 0.5 - 0.5 * np.cos(np.linspace(0, math.pi, ni))
    if no:
        x[-no:] *= 0.5 + 0.5 * np.cos(np.linspace(0, math.pi, no))
    return x


def rms(x):
    return float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))


def limit_peaks(x, cap, lookahead_ms=4.0):
    """Smooth look-ahead gain reduction around rare peaks (never amplifies)."""
    look = max(16, int(lookahead_ms * SR / 1000))
    gain_needed = np.minimum(1.0, cap / (np.abs(x) + 1e-12))
    # Start reducing a few milliseconds before each peak and recover just after it.
    held = minimum_filter1d(gain_needed, size=2 * look + 1, mode='nearest')
    smooth = uniform_filter1d(held, size=max(3, look - 1), mode='nearest')
    gain = np.minimum(smooth, gain_needed)
    return x * gain


def master(x, target_rms_db, ceiling_db):
    """RMS target plus a gentle look-ahead limiter, instead of turning the whole track down."""
    x = unit(x)
    cap = 10 ** (ceiling_db / 20.0)
    target_gain = 10 ** (target_rms_db / 20.0)
    for _ in range(16):
        x = unit(x) * target_gain
        if float(np.max(np.abs(x))) <= cap:
            break
        x = limit_peaks(x, cap)
    return x


def write(name, x, target_rms_db, ceiling_db, fade_in=1.0, fade_out=2.5):
    x = edges(np.asarray(x, dtype=np.float64), fade_in, fade_out)
    x = master(x, target_rms_db, ceiling_db)
    pcm = np.round(np.clip(x, -1, 1) * 32767.0).astype(np.int16)
    path = OUT / name
    wavfile.write(str(path), SR, pcm)
    peak = 20 * math.log10(float(np.max(np.abs(x))) + 1e-12)
    level = 20 * math.log10(rms(x) + 1e-12)
    print('%-29s %6.2fs  RMS %6.1f dBFS  peak %6.1f dBFS  %5.1f MB' % (
        name, len(x) / SR, level, peak, path.stat().st_size / 1e6))


def env_ar(n, attack, release):
    env = np.ones(n)
    na = min(max(2, int(attack * SR)), n // 2)
    nr = min(max(2, int(release * SR)), n // 2)
    env[:na] *= 0.5 - 0.5 * np.cos(np.linspace(0, math.pi, na))
    env[-nr:] *= 0.5 + 0.5 * np.cos(np.linspace(0, math.pi, nr))
    return env


def tone(freqs, attack=0.008, release=0.035, harm=0.08, harm_phase=0.0):
    phase = TAU * np.cumsum(freqs) / SR
    y = np.sin(phase) + harm * np.sin(2 * phase + harm_phase)
    return y * env_ar(len(y), attack, release)


def sweep(dur, f0, f1, curve=1.0, attack=0.008, release=0.035, harm=0.08):
    n = max(8, int(dur * SR))
    u = np.arange(n, dtype=np.float64) / max(1, n - 1)
    freqs = f0 * (f1 / f0) ** (u ** curve)
    return tone(freqs, attack, release, harm)


# ----------------------------------------------------------------------------
# Purr: a soft harmonic pulse with gentle breath noise. No sub-bass thumps.
# ----------------------------------------------------------------------------

def purr_core(duration, seed, base_f0=26.5, breath_period=3.5):
    rng = np.random.default_rng(seed)
    n = int(duration * SR)
    t = np.arange(n, dtype=np.float64) / SR
    drift = (1.1 * np.sin(TAU * 0.063 * t + rng.uniform(0, TAU)) +
             0.35 * np.sin(TAU * 0.21 * t + rng.uniform(0, TAU)))
    f0 = base_f0 + drift
    phase = TAU * np.cumsum(f0) / SR

    # Band-limited, formant-shaped sawtooth table; low harmonics give the purr body.
    size = 4096
    j = TAU * np.arange(size) / size
    table = np.zeros(size)
    for k in range(1, min(120, int(3200 / base_f0)) + 1):
        f = k * base_f0
        formant = (0.35 + 0.95 * math.exp(-((f - 270) / 150) ** 2) +
                   0.60 * math.exp(-((f - 760) / 260) ** 2) +
                   0.20 * math.exp(-((f - 1350) / 320) ** 2))
        phase_jitter = 0.5 * math.sin(k * 1.7 + seed)
        table += (formant / (k ** 0.80)) * np.sin(k * j + phase_jitter)
    table -= table.mean()
    table = unit(table)
    pos = (phase / TAU * size) % size
    idx = pos.astype(np.int64)
    frac = pos - idx
    wave = table[idx] * (1 - frac) + table[(idx + 1) % size] * frac

    # A cos-shaped pulse train makes the breathy noise "roll" at the purr rate.
    noise = bandpass(rng.standard_normal(n), 95, 1450)
    gate = (0.5 + 0.5 * np.cos(phase)) ** 1.7 + 0.08
    rough = unit(noise * gate)
    x = 0.84 * unit(wave) + 0.26 * rough
    x = bandpass(x, 58, 1800)
    slow = 0.86 + 0.09 * np.sin(TAU * 0.068 * t + rng.uniform(0, TAU)) + 0.05 * np.sin(
        TAU * 0.19 * t + rng.uniform(0, TAU))
    breath = 0.86 + 0.14 * np.sin(TAU * t / breath_period + rng.uniform(0, TAU))
    return unit(x) * slow * breath


def rain_bed(n, seed):
    """A soft, steady drizzle: low hiss plus tiny sparse droplets."""
    rng = np.random.default_rng(seed)
    hiss = unit(bandpass(rng.standard_normal(n), 420, 4800))
    t = np.arange(n, dtype=np.float64) / SR
    slow = 0.78 + 0.13 * np.sin(TAU * 0.071 * t + rng.uniform(0, TAU)) + 0.09 * np.sin(
        TAU * 0.23 * t + rng.uniform(0, TAU))
    hiss = hiss * slow

    # Poisson-distributed tiny decays make the droplets granular, not like a hiss-only bed.
    impulses = np.zeros(n)
    count = int(n * 62 / SR)
    places = rng.integers(0, n, count)
    impulses[places] = rng.uniform(0.15, 1.0, count)
    tau = 0.012
    env = signal.lfilter([1.0], [1.0, -math.exp(-1 / (tau * SR))], impulses)
    drops = unit(bandpass(rng.standard_normal(n), 1700, 7200) * env)
    return unit(0.62 * hiss + 0.38 * drops)


def wind_bed(n, seed):
    rng = np.random.default_rng(seed)
    t = np.arange(n, dtype=np.float64) / SR
    low = unit(bandpass(rng.standard_normal(n), 170, 1250))
    mod = (0.62 + 0.25 * np.sin(TAU * 0.058 * t + rng.uniform(0, TAU)) +
           0.13 * np.sin(TAU * 0.17 * t + rng.uniform(0, TAU)))
    leaves = unit(bandpass(rng.standard_normal(n), 1700, 5200))
    leaf_mod = 0.5 + 0.3 * np.sin(TAU * 0.11 * t + rng.uniform(0, TAU)) + 0.2 * np.sin(
        TAU * 0.29 * t + rng.uniform(0, TAU))
    return unit(low * mod + 0.10 * leaves * leaf_mod)


# ----------------------------------------------------------------------------
# Small birds: short high sweeps, soft whistles, and quick trills with air gaps.
# ----------------------------------------------------------------------------

def bird_syllable(kind, rng):
    if kind == 'peep':
        dur = rng.uniform(0.075, 0.145)
        f0 = rng.uniform(3150, 4300)
        if rng.random() < 0.68:
            f1 = f0 * rng.uniform(1.25, 1.65)
        else:
            f1 = f0 * rng.uniform(0.64, 0.82)
        return sweep(dur, f0, f1, curve=rng.uniform(0.75, 1.5), attack=0.008,
                     release=rng.uniform(0.028, 0.05), harm=0.09)
    if kind == 'trill':
        dur = rng.uniform(0.27, 0.52)
        n = int(dur * SR)
        t = np.arange(n, dtype=np.float64) / SR
        centre = rng.uniform(3650, 4800)
        rate = rng.uniform(24, 34)
        f = centre * (1 + 0.105 * np.sin(TAU * rate * t + rng.uniform(0, TAU)) +
                      0.035 * np.sin(TAU * rate * 0.41 * t + rng.uniform(0, TAU)))
        return tone(f, 0.055, 0.09, harm=0.07)
    if kind == 'warble':
        dur = rng.uniform(0.26, 0.50)
        n = int(dur * SR)
        t = np.arange(n, dtype=np.float64) / SR
        centre = rng.uniform(3700, 4250)
        rate = rng.uniform(6.5, 11.0)
        f = centre * (1 + rng.uniform(0.08, 0.16) * np.sin(TAU * rate * t + rng.uniform(0, TAU)) +
                      0.035 * np.sin(TAU * rate * 0.47 * t + rng.uniform(0, TAU)))
        return tone(f, 0.045, 0.08, harm=0.06)
    if kind == 'whistle':
        dur = rng.uniform(0.25, 0.46)
        f0 = rng.uniform(2750, 3350)
        f1 = rng.uniform(3050, 3850)
        n = int(dur * SR)
        u = np.linspace(0, 1, n)
        arch = 1 + 0.025 * np.sin(math.pi * u)
        return sweep(dur, f0, f1, curve=0.8, attack=0.04, release=0.08, harm=0.035) * arch
    # short chip
    dur = rng.uniform(0.036, 0.065)
    return sweep(dur, rng.uniform(5800, 6900), rng.uniform(4400, 5300), curve=0.9,
                 attack=0.006, release=0.018, harm=0.04)


def bird_phrase(rng, species):
    parts = []
    cursor = 0
    if species == 'sparrow':
        count = int(rng.integers(2, 6))
        kinds = ['peep'] * count
        gaps = [rng.uniform(0.075, 0.17) for _ in range(count)]
    elif species == 'warbler':
        count = int(rng.integers(2, 5))
        kinds = list(rng.choice(['warble', 'trill', 'chip'], count, p=[0.48, 0.34, 0.18]))
        gaps = [rng.uniform(0.05, 0.13) for _ in range(count)]
    elif species == 'finch':
        count = int(rng.integers(1, 4))
        kinds = list(rng.choice(['whistle', 'chip', 'whistle'], count))
        gaps = [rng.uniform(0.11, 0.28) for _ in range(count)]
    else:  # distant chatter
        count = int(rng.integers(4, 9))
        kinds = list(rng.choice(['peep', 'chip', 'chip'], count))
        gaps = [rng.uniform(0.045, 0.095) for _ in range(count)]
    for kind, gap in zip(kinds, gaps):
        y = bird_syllable(str(kind), rng)
        if cursor == 0:
            cursor = max(1, int(rng.uniform(0.0, 0.04) * SR))
        if len(parts) > 0:
            cursor += int(gap * SR)
        parts.append((cursor, y))
        cursor += len(y)
    total = max(off + len(y) for off, y in parts)
    out = np.zeros(total)
    for off, y in parts:
        out[off:off + len(y)] += y
    return out


def add_echo(x, echoes):
    out = x.copy()
    for delay, gain in echoes:
        d = int(delay * SR)
        out[d:] += gain * x[:-d]
    return out


def make_birds(name, duration, seed, phrase_count, bed_ratio, echoes, target, ceiling):
    rng = np.random.default_rng(seed)
    n = int(duration * SR)
    buf = np.zeros(n)
    species = ['sparrow', 'warbler', 'finch', 'chatter']
    probs = [0.34, 0.30, 0.22, 0.14] if bed_ratio >= 0.3 else [0.39, 0.27, 0.22, 0.12]
    for _ in range(phrase_count):
        sp = str(rng.choice(species, p=probs))
        phrase = bird_phrase(rng, sp)
        if len(phrase) >= n - 2 * SR:
            continue
        start = int(rng.uniform(0.8, duration - len(phrase) / SR - 1.8) * SR)
        gain = rng.uniform(0.34, 1.0)
        buf[start:start + len(phrase)] += gain * phrase
    buf = add_echo(buf, echoes)
    event_level = max(rms(buf), 1e-8)
    if bed_ratio > 0:
        buf += wind_bed(n, seed + 99) * event_level * bed_ratio
    write(name, buf, target, ceiling, fade_in=1.3, fade_out=3.0)


# ----------------------------------------------------------------------------
# Crickets: several soft high-pitched pulse trains at slightly different tempos.
# ----------------------------------------------------------------------------

def cricket_chirp(freq, pulse_count, pulse_ms, gap_ms, rng):
    plen = int(pulse_ms / 1000 * SR)
    gap = int(gap_ms / 1000 * SR)
    total = gap * (pulse_count - 1) + plen
    out = np.zeros(total)
    for j in range(pulse_count):
        n = plen
        t = np.arange(n, dtype=np.float64) / SR
        # Two close frequencies give the call a slightly broadband, less "beepy" tone.
        y = np.sin(TAU * freq * t + rng.uniform(0, TAU)) + 0.085 * np.sin(
            TAU * (freq * 1.93) * t + rng.uniform(0, TAU))
        env = (np.sin(np.linspace(0, math.pi, n)) ** 2) * np.exp(-t / (pulse_ms / 1000 * 0.70))
        out[j * gap:j * gap + n] += y * env
    return out


def make_crickets(name, duration, seed):
    n = int(duration * SR)
    rng = np.random.default_rng(seed)
    buf = np.zeros(n)
    voices = [
        # freq, pulses, pulse_ms, pulse gap_ms, repeat s, amplitude, offset s
        (4180, 4, 17, 31, 0.56, 0.22, 0.12),
        (3730, 3, 21, 36, 0.72, 0.115, 0.36),
        (4870, 5, 14, 24, 0.64, 0.070, 0.22),
        (5320, 3, 15, 28, 1.08, 0.040, 0.51),
        (3520, 4, 18, 32, 0.84, 0.060, 0.30),
    ]
    for freq, npulse, pms, gms, period, amp, offset in voices:
        t = offset
        i = 0
        while t < duration - 0.5:
            chirp = cricket_chirp(freq * (1 + rng.normal(0, 0.004)), npulse, pms, gms, rng)
            level = amp * (0.72 + 0.20 * math.sin(TAU * t / (period * 17.0) + rng.uniform(0, TAU)))
            start = int(t * SR)
            stop = min(n, start + len(chirp))
            buf[start:stop] += chirp[:stop - start] * level
            period_now = period * (1 + 0.03 * math.sin(TAU * i * 0.031 + offset))
            t += period_now * rng.uniform(0.97, 1.03)
            i += 1
    # Very quiet night air so the high calls never sit on hard digital silence.
    air = unit(bandpass(rng.standard_normal(n), 180, 1500))
    tt = np.arange(n) / SR
    air *= 0.74 + 0.16 * np.sin(TAU * 0.052 * tt + rng.uniform(0, TAU))
    buf += air * rms(buf) * 0.16
    write(name, buf, -28.0, -8.0, fade_in=1.5, fade_out=2.5)


# ----------------------------------------------------------------------------
# Hunting / play sounds: rustling, squeaks, paper, soft feathers, jingles, treats.
# ----------------------------------------------------------------------------

def leaf_rustle(duration, rng):
    n = int(duration * SR)
    t = np.arange(n, dtype=np.float64) / SR
    high = unit(bandpass(rng.standard_normal(n), 1200, 6500))
    grain = np.abs(bandpass(rng.standard_normal(n), 11 + rng.uniform(0, 8), 42 + rng.uniform(0, 22), 1))
    grain = uniform_filter1d(grain, size=max(3, int(0.002 * SR)))
    grain = grain / (np.max(grain) + 1e-9)
    contour = np.sin(math.pi * np.linspace(0, 1, n)) ** 1.45
    y = unit(high * (0.22 + 0.78 * grain) * contour)
    # A handful of tiny leaf ticks.
    for _ in range(int(duration * 9 + rng.integers(0, 4))):
        hit = rng.uniform(0.003, 0.012)
        m = max(8, int(hit * SR))
        tick = bandpass(rng.standard_normal(m), 2200, 7000) * env_ar(m, 0.001, hit * 0.85)
        pos = int(rng.uniform(0, max(1, n - m)))
        y[pos:pos + m] += tick * rng.uniform(0.2, 0.9) * 2.0
    return unit(y)


def squeak_bout(rng):
    count = int(rng.integers(1, 4))
    cursor = 0
    chunks = []
    for _ in range(count):
        dur = rng.uniform(0.055, 0.125)
        f0 = rng.uniform(4600, 6600)
        direction = rng.choice([-1.0, 1.0])
        f1 = f0 * (1.0 + direction * rng.uniform(0.10, 0.24))
        y = sweep(dur, f0, f1, curve=rng.uniform(0.8, 1.3), attack=0.006, release=0.028, harm=0.065)
        chunks.append((cursor, y))
        cursor += len(y) + int(rng.uniform(0.055, 0.12) * SR)
    out = np.zeros(cursor)
    for pos, y in chunks:
        out[pos:pos + len(y)] += y
    return out


def make_mouse_leaves():
    duration = 70.0
    n = int(duration * SR)
    rng = np.random.default_rng(7101)
    buf = np.zeros(n)
    bout_count = 11
    for i in range(bout_count):
        dur = rng.uniform(0.55, 1.65)
        ev = leaf_rustle(dur, rng)
        centre = (i + 0.5 + rng.uniform(-0.28, 0.28)) * duration / bout_count
        start = max(int(0.4 * SR), int((centre - dur / 2) * SR))
        stop = min(n, start + len(ev))
        level = rng.uniform(0.32, 0.85)
        buf[start:stop] += ev[:stop - start] * level
        if rng.random() < 0.74:
            sq = squeak_bout(rng)
            when = centre + dur * rng.uniform(0.50, 1.05) + rng.uniform(0.08, 0.45)
            p = int(when * SR)
            stop = min(n, p + len(sq))
            if p < n:
                buf[p:stop] += sq[:stop - p] * rng.uniform(0.10, 0.22)
    bg = unit(bandpass(rng.standard_normal(n), 550, 4500))
    buf += bg * rms(buf) * 0.07
    write('mouse_leaves_hunt.wav', buf, -34.0, -8.0, fade_in=0.5, fade_out=1.5)


def paper_burst(duration, rng):
    n = int(duration * SR)
    noise = bandpass(rng.standard_normal(n), 1250, 6500)
    impulses = np.zeros(n)
    count = int(n * rng.uniform(170, 310) / SR)
    places = rng.integers(0, n, count)
    impulses[places] = rng.uniform(0.15, 1.0, count)
    tau = rng.uniform(0.0025, 0.006)
    env = signal.lfilter([1.0], [1.0, -math.exp(-1 / (tau * SR))], impulses)
    # A second slower contour keeps the burst from sounding like constant static.
    slow = unit(bandpass(rng.standard_normal(n), 2.5, 13, 1))
    contour = np.sin(math.pi * np.linspace(0, 1, n)) ** 0.85
    env = env * (0.25 + 0.75 * np.clip((slow + 1.0) / 2.5, 0, 1))
    return unit(noise * env * contour)


def make_paper_play():
    duration = 80.0
    n = int(duration * SR)
    rng = np.random.default_rng(7202)
    buf = np.zeros(n)
    bursts = 12
    for i in range(bursts):
        dur = rng.uniform(0.28, 1.28)
        ev = paper_burst(dur, rng)
        centre = (i + 0.5 + rng.uniform(-0.3, 0.3)) * duration / bursts
        start = max(int(0.4 * SR), int((centre - dur / 2) * SR))
        stop = min(n, start + len(ev))
        path = ev * rng.uniform(0.28, 0.85)
        # Soft rounded onset avoids a paper-slap transient.
        path *= env_ar(len(path), min(0.18, dur * 0.42), min(0.22, dur * 0.40))
        buf[start:stop] += path[:stop - start]
    air = unit(bandpass(rng.standard_normal(n), 140, 900))
    buf += air * rms(buf) * 0.025
    write('paper_crinkle_play.wav', buf, -36.0, -7.5, fade_in=0.7, fade_out=1.5)


def flutter_event(duration, rng):
    n = int(duration * SR)
    t = np.arange(n, dtype=np.float64) / SR
    high = unit(bandpass(rng.standard_normal(n), 620, 3300))
    rate0 = rng.uniform(16.0, 23.0)
    rate = rate0 * (1.0 - 0.22 * t / max(duration, 0.01))
    phase = TAU * np.cumsum(rate) / SR
    gate = (0.5 + 0.5 * np.sin(phase + rng.uniform(0, TAU))) ** 1.25
    low = unit(bandpass(rng.standard_normal(n), 170, 720))
    contour = np.sin(math.pi * np.linspace(0, 1, n)) ** 1.15
    y = (0.90 * high * gate + 0.35 * low * (0.55 + 0.45 * gate)) * contour
    return unit(y)


def make_feather_play():
    duration = 60.0
    n = int(duration * SR)
    rng = np.random.default_rng(7303)
    buf = np.zeros(n)
    count = 12
    for i in range(count):
        dur = rng.uniform(0.32, 1.12)
        ev = flutter_event(dur, rng)
        centre = (i + 0.5 + rng.uniform(-0.29, 0.29)) * duration / count
        start = max(int(0.3 * SR), int((centre - dur / 2) * SR))
        stop = min(n, start + len(ev))
        env = env_ar(len(ev), min(0.18, dur * 0.34), min(0.28, dur * 0.42))
        buf[start:stop] += (ev * env * rng.uniform(0.28, 0.88))[:stop - start]
    air = unit(bandpass(rng.standard_normal(n), 150, 950))
    buf += air * rms(buf) * 0.03
    write('feather_flutter_play.wav', buf, -33.5, -8.0, fade_in=0.7, fade_out=1.5)


def bell_hit(rng, base, amp=1.0):
    dur = rng.uniform(0.16, 0.34)
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float64) / SR
    y = np.zeros(n)
    ratios = [1.0, 1.78, 2.66, 3.79]
    gains = [1.0, 0.48, 0.24, 0.12]
    for j, (rat, gain) in enumerate(zip(ratios, gains)):
        f = base * rat * (1 + rng.uniform(-0.008, 0.008))
        if f > 11000:
            continue
        tau = (0.105 / (1 + j * 0.85)) * rng.uniform(0.8, 1.25)
        phase = rng.uniform(0, TAU)
        y += gain * np.sin(TAU * f * t + phase) * np.exp(-t / tau)
    y *= 1 - np.exp(-t / 0.0025)
    return y * amp


def bell_roll_event(duration, rng):
    n = int(duration * SR)
    out = np.zeros(n)
    base = rng.uniform(3050, 3950)
    cursor = 0.0
    hits = 0
    while cursor < duration - 0.04:
        # A glint of high partials, very short and never a harsh clang.
        hit = bell_hit(rng, base, rng.uniform(0.28, 1.0))
        p = int(cursor * SR)
        gain = math.sin(math.pi * cursor / duration) ** 0.55
        stop = min(n, p + len(hit))
        out[p:stop] += hit[:stop - p] * gain
        hits += 1
        cursor += rng.uniform(0.055, 0.19)
    # Faint rolling/rolling-on-wood texture underneath the small bell.
    roll = unit(bandpass(rng.standard_normal(n), 260, 1250))
    t = np.arange(n, dtype=np.float64) / SR
    roll *= 0.25 + 0.2 * np.sin(TAU * rng.uniform(4, 8) * t + rng.uniform(0, TAU))
    out += roll * np.max(np.abs(out)) * 0.045
    out = edges(out, min(0.16, duration * 0.28), min(0.25, duration * 0.36))
    return unit(out)


def make_bell_play():
    duration = 75.0
    n = int(duration * SR)
    rng = np.random.default_rng(7404)
    buf = np.zeros(n)
    count = 12
    for i in range(count):
        dur = rng.uniform(0.72, 1.9)
        ev = bell_roll_event(dur, rng)
        centre = (i + 0.5 + rng.uniform(-0.3, 0.3)) * duration / count
        start = max(int(0.3 * SR), int((centre - dur / 2) * SR))
        stop = min(n, start + len(ev))
        buf[start:stop] += (ev * rng.uniform(0.25, 0.8))[:stop - start]
    air = unit(bandpass(rng.standard_normal(n), 160, 1000))
    buf += air * rms(buf) * 0.025
    write('bell_ball_play.wav', buf, -33.5, -9.0, fade_in=0.7, fade_out=1.5)


def rattle_shake(rng, dur):
    n = int(dur * SR)
    out = np.zeros(n)
    cursor = 0.0
    while cursor < dur - 0.04:
        # One tiny kibble/clink using damped band-limited noise.
        m = int(rng.uniform(0.018, 0.032) * SR)
        grain = bandpass(rng.standard_normal(m), 700, 3400) * env_ar(
            m, rng.uniform(0.006, 0.012), m / SR * 0.65)
        p = int(cursor * SR)
        stop = min(n, p + m)
        out[p:stop] += grain[:stop - p] * rng.uniform(0.25, 1.0)
        cursor += rng.uniform(0.011, 0.028)
    # A little rounded body resonance from the treat container.
    t = np.arange(n, dtype=np.float64) / SR
    body = np.sin(TAU * rng.uniform(280, 380) * t) * np.exp(-t / rng.uniform(0.045, 0.08))
    out += body * np.max(np.abs(out)) * 0.055
    out *= env_ar(n, 0.045, min(0.08, dur * 0.40))
    return unit(out)


def treat_bout(rng):
    # Several quick shakes of a jar, then a pause before the next bout.
    shakes = int(rng.integers(3, 7))
    total = []
    for k in range(shakes):
        dur = rng.uniform(0.085, 0.19)
        y = rattle_shake(rng, dur)
        gain = (0.35 + 0.65 * math.sin(math.pi * (k + 0.5) / shakes)) * rng.uniform(0.75, 1.0)
        total.append((y, gain))
        total.append((np.zeros(int(rng.uniform(0.035, 0.085) * SR)), 0))
    n = max(len(y) for y, _ in total)
    cursor = 0
    out = np.zeros(sum(len(y) for y, _ in total) + 8)
    for y, gain in total:
        if len(y) == 0:
            cursor += 0
        else:
            out[cursor:cursor + len(y)] += y * gain
            cursor += len(y)
    if np.max(np.abs(out)) > 0:
        out = unit(out)
        out = edges(out, min(0.24, len(out) / SR * 0.35), min(0.26, len(out) / SR * 0.35))
    return out


def make_treat_play():
    duration = 55.0
    n = int(duration * SR)
    rng = np.random.default_rng(7505)
    buf = np.zeros(n)
    count = 11
    for i in range(count):
        ev = treat_bout(rng)
        centre = (i + 0.5 + rng.uniform(-0.3, 0.3)) * duration / count
        start = max(int(0.3 * SR), int((centre - len(ev) / SR / 2) * SR))
        stop = min(n, start + len(ev))
        buf[start:stop] += (ev * rng.uniform(0.3, 0.82))[:stop - start]
    air = unit(bandpass(rng.standard_normal(n), 140, 1000))
    buf += air * rms(buf) * 0.025
    write('treat_rattle_play.wav', buf, -33.0, -8.0, fade_in=0.6, fade_out=1.8)


def _short_chirp(f0, f1, dur, amp=0.35, vib=0):
    n = int(SR * dur)
    t = np.linspace(0, dur, n, endpoint=False)
    f = f0 + (f1 - f0) * (t / dur)
    if vib:
        f = f + vib * np.sin(TAU * 28 * t)
    phase = TAU * np.cumsum(f) / SR
    return amp * (np.sin(np.pi * t / dur) ** 2) * np.sin(phase)


def _silence(dur):
    return np.zeros(int(SR * dur))


def _write_short(name, data):
    pcm = np.round(np.clip(data, -1, 1) * 32767.0).astype(np.int16)
    wavfile.write(str(OUT / name), SR, pcm)
    print('%-29s %6.2fs  short attention sound' % (name, len(data) / SR))


def make_short_sounds():
    """Four classic short attention sounds, kept deliberately simple and soft."""
    parts = []
    for _ in range(5):
        parts += [_short_chirp(3200, 5600, .085, .30, 300), _silence(.055),
                  _short_chirp(5600, 3800, .070, .25, 200), _silence(.12)]
    _write_short('bird_chirp_1.wav', np.concatenate(parts))

    parts = []
    for i in range(8):
        parts += [_short_chirp(4200, 6200 if i % 2 else 4900, .05, .22, 250), _silence(.035)]
    _write_short('bird_chirp_2.wav', np.concatenate(parts))

    parts = []
    for i in range(3):
        t = np.linspace(0, .16, int(SR * .16), endpoint=False)
        f = 6500 + 2200 * np.sin(TAU * (8 + i) * t)
        phase = TAU * np.cumsum(f) / SR
        env = np.sin(np.pi * t / .16) ** .7
        parts += [.25 * env * np.sin(phase), _silence(.09)]
    _write_short('mouse_squeak_1.wav', np.concatenate(parts))

    rng = np.random.default_rng(7)
    n = int(SR * 2.2)
    spectrum = np.fft.rfft(rng.normal(0, 1, n))
    freqs = np.fft.rfftfreq(n, 1 / SR)
    spectrum[(freqs < 2000) | (freqs > 9000)] *= .05
    noise = np.fft.irfft(spectrum, n)
    envelope = np.zeros(n)
    for _ in range(22):
        pos = int(rng.uniform(.05, 2.0) * SR)
        length = int(rng.uniform(.01, .05) * SR)
        envelope[pos:pos + length] += rng.uniform(.4, 1.0)
    noise = noise * envelope
    _write_short('crinkle_1.wav', noise / np.max(np.abs(noise)) * .6)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    make_short_sounds()

    p = purr_core(200.0, 6101, 26.5, 3.4)
    write('purr_sunbeam_long.wav', p, -23.0, -6.5, fade_in=2.5, fade_out=4.0)

    p2 = purr_core(210.0, 6102, 25.6, 4.0)
    rain = rain_bed(len(p2), 6103)
    write('purr_rain_drift.wav', 0.84 * unit(p2) + 0.16 * rain, -24.0, -7.5, fade_in=2.5, fade_out=4.5)

    make_birds('bird_garden_long.wav', 180.0, 6201, 34, 0.42,
               [(0.11, 0.12), (0.24, 0.055), (0.41, 0.025)], target=-28.5, ceiling=-7.5)
    make_crickets('night_crickets_long.wav', 150.0, 6301)
    make_birds('window_bird_watch.wav', 85.0, 6202, 17, 0.20,
               [(0.075, 0.075), (0.17, 0.03)], target=-33.0, ceiling=-8.0)
    make_mouse_leaves()
    make_paper_play()
    make_feather_play()
    make_bell_play()
    make_treat_play()


if __name__ == '__main__':
    main()
