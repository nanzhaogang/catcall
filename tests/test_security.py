import json
import os
import stat

import app
from conftest import TEST_PASSWORD


def test_first_run_bootstraps_salted_password_hash(client):
    stored = app.CFG['password']
    assert stored.startswith('pbkdf2_sha256$')
    assert TEST_PASSWORD not in stored
    assert app.verify_password(TEST_PASSWORD, stored)
    assert not app.verify_password('wrong', stored)
    saved = json.loads(app.CFG_PATH.read_text(encoding='utf-8'))
    assert saved['password'] == stored
    assert stat.S_IMODE(os.stat(app.CFG_PATH).st_mode) == 0o600


def test_hashes_are_salted_and_never_plaintext():
    one = app.hash_password('same-password')
    two = app.hash_password('same-password')
    assert one != two
    assert 'same-password' not in one
    assert app.verify_password('same-password', one)
    assert not app.verify_password('same-password', two.replace('pbkdf2_sha256', 'unknown'))


def test_public_and_private_routes(client):
    assert client.get('/healthz').json() == {'ok': True}
    assert client.get('/', follow_redirects=False).status_code == 303
    assert client.get('/login').status_code == 200
    assert client.get('/api/status').status_code == 401
    assert client.post('/api/stop').status_code == 401
    assert client.post('/login', data={'password': 'wrong'}).status_code == 401


def test_login_session_and_logout(client):
    assert client.post('/login', data={'password': TEST_PASSWORD}, follow_redirects=False).status_code == 303
    page = client.get('/')
    assert page.status_code == 200
    assert 'stopBtn' in page.text and 'stopPlay()' in page.text
    assert page.headers['cache-control'] == 'no-store'
    assert client.get('/api/status').status_code == 200
    assert client.get('/logout', follow_redirects=False).status_code == 303
    assert client.get('/api/status').status_code == 401
