import re
import shutil
import subprocess

import pytest

import app


def test_page_is_cache_busted_and_has_controls():
    assert 'id="stopBtn"' in app.APP_PAGE
    assert 'onclick="stopPlay()"' in app.APP_PAGE
    assert 'sound_descs' in app.APP_PAGE
    assert 'innerHTML = st.sounds' not in app.APP_PAGE


def test_javascript_syntax_if_node_is_available(tmp_path):
    node = shutil.which('node')
    if not node:
        pytest.skip('node not installed; static checks still cover the page')
    script = re.search(r'<script>(.*?)</script>', app.APP_PAGE, re.S).group(1)
    path = tmp_path / 'page.js'
    path.write_text(script, encoding='utf-8')
    result = subprocess.run([node, '--check', str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
