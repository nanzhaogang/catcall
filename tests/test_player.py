import os
import subprocess
import sys
import threading
import time

import app


def test_process_group_can_be_terminated():
    proc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            start_new_session=True)
    try:
        app._terminate_play_process(proc)
        assert proc.poll() is not None
    finally:
        if proc.poll() is None:
            proc.kill()


def test_stop_interrupts_active_playback_and_releases_busy(monkeypatch, logged_in):
    name = 'dummy-test.wav'
    target = app.SOUNDS / name
    target.write_bytes(b'NOT_REAL_AUDIO_TEST_ONLY')
    real_popen = subprocess.Popen

    def fake_paplay(path, sink=None, timeout=600):
        """Stand-in for paplay that uses the same process-group lifecycle."""
        cmd = [sys.executable, '-c', 'import time; time.sleep(30)']
        proc = real_popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          start_new_session=True)
        with app._play_lock:
            app._play_proc = proc
        try:
            out, err = proc.communicate(timeout=timeout)
            return subprocess.CompletedProcess(cmd, proc.returncode, out or '', err or '')
        finally:
            with app._play_lock:
                if app._play_proc is proc:
                    app._play_proc = None

    monkeypatch.setattr(app, 'paplay', fake_paplay)
    try:
        r = logged_in.post('/api/play', json={'sound': name}).json()
        assert r == {'ok': True}
        deadline = time.time() + 3
        while time.time() < deadline and app._play_proc is None:
            time.sleep(.02)
        assert app._play_proc is not None
        status = logged_in.get('/api/status').json()
        assert status['playing'] is True and status['playing_sound'] == name
        assert logged_in.post('/api/play', json={'sound': name}).json().get('busy') is True

        t0 = time.time()
        stopped = logged_in.post('/api/stop').json()
        assert time.time() - t0 < 2.0
        assert stopped == {'ok': True, 'was_playing': True, 'playing': False}
        assert not app.is_playing()
        assert app._play_proc is None
        logs = logged_in.get('/api/logs').json()['logs']
        assert '手动停止' in logs[0] and name in logs[0]

        # A new request after cancellation must start a fresh playback, not inherit busy.
        assert logged_in.post('/api/play', json={'sound': name}).json() == {'ok': True}
        deadline = time.time() + 3
        while time.time() < deadline and app._play_busy:
            time.sleep(.02)
        assert logged_in.post('/api/stop').json()['was_playing'] is True
    finally:
        try:
            target.unlink()
        except FileNotFoundError:
            pass
        with app._play_lock:
            proc = app._play_proc
        if proc is not None and proc.poll() is None:
            app._terminate_play_process(proc)
