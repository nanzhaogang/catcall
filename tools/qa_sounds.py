#!/usr/bin/env python3
"""Check format, duration, loudness, true peak and clipping of the demo sound pack."""
import glob
import os
import re
import subprocess
import sys
from pathlib import Path
import wave

import numpy as np

EXPECTED = {
    # Original-style short attention sounds
    'bird_chirp_1.wav': 1.65,
    'bird_chirp_2.wav': 0.68,
    'mouse_squeak_1.wav': 0.75,
    'crinkle_1.wav': 2.20,
    # Extended gentle sound pack
    'purr_sunbeam_long.wav': 200,
    'purr_rain_drift.wav': 210,
    'bird_garden_long.wav': 180,
    'night_crickets_long.wav': 150,
    'window_bird_watch.wav': 85,
    'mouse_leaves_hunt.wav': 70,
    'paper_crinkle_play.wav': 80,
    'feather_flutter_play.wav': 60,
    'bell_ball_play.wav': 75,
    'treat_rattle_play.wav': 55,
}
LONG_TRACKS = {k for k, v in EXPECTED.items() if v >= 55}

folder = Path(sys.argv[1] if len(sys.argv) > 1 else
              os.environ.get('CATCALL_SOUNDS_DIR') or
              Path(__file__).resolve().parent.parent / 'sounds')


def integrate(path):
    try:
        proc = subprocess.run(
            ['ffmpeg', '-nostdin', '-hide_banner', '-nostats', '-i', str(path), '-filter_complex',
             'ebur128=peak=true', '-f', 'null', '-'],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors='ignore', timeout=90)
    except subprocess.TimeoutExpired:
        raise AssertionError('ffmpeg loudness analysis timed out for ' + str(path))
    out = proc.stderr.replace('\r', '\n')
    integrated = re.findall(r'I:\s+(-?\d+(?:\.\d+)?)\s+LUFS', out)
    peaks = re.findall(r'Peak:\s+(-?\d+(?:\.\d+)?)\s+dBFS', out)
    if proc.returncode != 0 or not integrated or not peaks:
        raise AssertionError('ffmpeg loudness analysis failed for ' + str(path))
    return float(integrated[-1]), float(peaks[-1])


def main():
    files = sorted(glob.glob(str(folder / '*.wav')))
    found = {os.path.basename(p) for p in files}
    assert found, 'no WAV files found in ' + str(folder)
    missing = set(EXPECTED) - found
    if missing:
        print('NOTE: optional/not generated:', ', '.join(sorted(missing)))
    checked = 0
    for path in files:
        name = os.path.basename(path)
        if name not in EXPECTED:
            continue  # voice clips and user additions are not part of this fixed pack
        with wave.open(path, 'rb') as w:
            sr, ch, sw, n, comp = (w.getframerate(), w.getnchannels(), w.getsampwidth(),
                                   w.getnframes(), w.getcomptype())
            x = np.frombuffer(w.readframes(n), dtype='<i2').astype(np.float64) / 32768
        assert (sr, ch, sw, comp) == (44100, 1, 2, 'NONE'), name
        duration = n / sr
        assert abs(duration - EXPECTED[name]) < 0.02, (name, duration)
        peak = 20 * np.log10(np.max(np.abs(x)) + 1e-12)
        clipped = int(np.sum(np.abs(x) > .999))
        assert clipped == 0
        lufs, true_peak = integrate(path)
        if name in LONG_TRACKS:
            assert -26 < lufs < -21, (name, lufs)
            assert true_peak <= -6.0, (name, true_peak)
        else:
            # The short sounds are intentionally a little louder than the long beds.
            assert -36 < lufs < -15, (name, lufs)
            assert true_peak <= -3.0, (name, true_peak)
        print('%-28s %6.2fs | %6.1f LUFS | peak %5.1f dBFS | clipped 0' % (
            name, duration, lufs, true_peak))
        checked += 1
    assert checked == len(EXPECTED), (checked, len(EXPECTED))
    print('PASS: %d demo tracks checked.' % checked)


if __name__ == '__main__':
    main()
