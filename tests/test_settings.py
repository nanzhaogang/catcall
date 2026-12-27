import json
import time

import app


def test_status_describes_catalog(monkeypatch, logged_in):
    app.CFG['bt_mac'] = 'AA:BB:CC:DD:EE:FF'
    monkeypatch.setattr(app, 'bt_info', lambda mac: True)
    monkeypatch.setattr(app, 'list_sounds', lambda: ['bird_chirp_1.wav', 'purr_sunbeam_long.wav'])
    status = logged_in.get('/api/status').json()
    assert status['playing'] is False and status['playing_sound'] == ''
    assert status['bt_connected'] is True
    assert status['sound_descs']['bird_chirp_1.wav'].startswith('鸟叫')
    assert '呼噜' in status['sound_descs']['purr_sunbeam_long.wav']
    assert len(status['sound_descs']) == len(status['sounds']) == 2


def test_autosave_validation_and_volume_apply(monkeypatch, logged_in):
    monkeypatch.setattr(app, 'apply_volume_level', lambda level: level == 43)
    before = {k: app.CFG[k] for k in ('start', 'end', 'interval_min', 'interval_max', 'volume')}

    bad = logged_in.post('/api/settings', json={'interval_min': 50, 'interval_max': 10})
    assert bad.status_code == 400 and bad.json()['ok'] is False
    assert {k: app.CFG[k] for k in before} == before
    assert logged_in.post('/api/settings', json={'start': '25:61'}).status_code == 400
    assert logged_in.post('/api/settings', json={'volume': 101}).status_code == 400

    r = logged_in.post('/api/settings', json={
        'start': '21:30', 'end': '23:00', 'interval_min': 25, 'interval_max': 35})
    assert r.status_code == 200 and r.json()['ok'] is True
    assert device_settings() == {'start': '21:30', 'end': '23:00', 'interval_min': 25, 'interval_max': 35}
    # No volume key -> the audio sink is not touched.
    assert r.json()['volume_applied'] is None

    r = logged_in.post('/api/settings', json={'volume': 43})
    body = r.json()
    assert body['ok'] is True and body['volume_applied'] is True
    assert app.CFG['volume'] == 43
    # Persisted on disk in the configured data directory, not in the source tree.
    stored = json.loads(app.CFG_PATH.read_text(encoding='utf-8'))
    assert stored['volume'] == 43 and stored['start'] == '21:30'
    assert app.CFG_PATH.parent == app.DATA


def device_settings():
    return {k: app.CFG[k] for k in ('start', 'end', 'interval_min', 'interval_max')}


def test_toggle_outside_window_schedules_after_next_opening(monkeypatch, logged_in):
    monkeypatch.setattr(app, 'in_window', lambda now=None: False)
    monkeypatch.setattr(app, 'next_window_start_epoch', lambda: time.time() + 7200)
    monkeypatch.setattr(app, 'pick_interval', lambda: 123)
    now = time.time()
    r = logged_in.post('/api/toggle', json={'enabled': True}).json()
    assert r['enabled'] is True
    assert now + 7200 + 123 <= r['next_play'] <= time.time() + 7200 + 123
    assert logged_in.get('/api/status').json()['next_play'] == r['next_play']

    stopped = logged_in.post('/api/toggle', json={'enabled': False}).json()
    assert stopped['enabled'] is False and stopped['next_play'] == 0
    assert logged_in.get('/api/status').json()['next_play'] == 0


def test_stop_when_idle_is_harmless(logged_in):
    r = logged_in.post('/api/stop').json()
    assert r == {'ok': True, 'was_playing': False, 'playing': False}
