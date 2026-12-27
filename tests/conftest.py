"""Test bootstrap: isolate runtime data and set the initial admin password."""
import copy
import os
import tempfile

_runtime = tempfile.TemporaryDirectory(prefix='catcall-tests-')
os.environ['CATCALL_HOME'] = _runtime.name
os.environ['CATCALL_ADMIN_PASSWORD'] = 'test-only-password'
os.environ['CATCALL_AUDIO_USER'] = ''
os.environ['CATCALL_COOKIE_SECURE'] = ''

import pytest
from fastapi.testclient import TestClient

import app as catcall_app

TEST_PASSWORD = 'test-only-password'
_BOOTSTRAPPED_HASH = catcall_app.CFG['password']


@pytest.fixture(autouse=True)
def isolated_state(monkeypatch):
    """Reset in-memory globals and keep the scheduler thread out of unit tests."""
    catcall_app.CFG.clear()
    catcall_app.CFG.update(copy.deepcopy(catcall_app.DEFAULTS))
    catcall_app.CFG['password'] = _BOOTSTRAPPED_HASH
    catcall_app._state['next_play'] = 0
    catcall_app._play_cancel.clear()
    with catcall_app._play_lock:
        catcall_app._play_busy = False
        catcall_app._playing_name = ''
        catcall_app._play_proc = None
    monkeypatch.setattr(catcall_app, 'scheduler_loop', lambda: None)
    yield
    with catcall_app._play_lock:
        proc = catcall_app._play_proc
        catcall_app._play_proc = None
        catcall_app._play_busy = False
        catcall_app._playing_name = ''
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, 9)
        except ProcessLookupError:
            pass


@pytest.fixture()
def client():
    with TestClient(catcall_app.app) as c:
        yield c


@pytest.fixture()
def logged_in(client):
    resp = client.post('/login', data={'password': TEST_PASSWORD}, follow_redirects=False)
    assert resp.status_code == 303
    return client
