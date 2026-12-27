#!/usr/bin/env python3
"""CatCall — a small self-hosted sound companion for indoor cats.

The app is intentionally a single Python service: FastAPI, an inline responsive
UI, a scheduler, and a small amount of Linux audio plumbing. Runtime paths and
the account that owns the audio session are configured with environment
variables so the same source works on a laptop, a mini PC, or a single-board computer.
"""
import os
import json
import time
import random
import threading
import subprocess
import secrets
import hmac
import hashlib
import re
import asyncio
import signal
import sys
import pwd
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, Request, Response, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
import uvicorn

BASE = Path(os.environ.get('CATCALL_HOME') or Path(__file__).resolve().parent).expanduser()
SOUNDS = Path(os.environ.get('CATCALL_SOUNDS_DIR') or BASE / 'sounds').expanduser()
DATA = Path(os.environ.get('CATCALL_DATA_DIR') or BASE / 'data').expanduser()
HOST = os.environ.get('CATCALL_HOST', '127.0.0.1')
PORT = int(os.environ.get('CATCALL_PORT', '8077'))
AUDIO_USER = os.environ.get('CATCALL_AUDIO_USER', '').strip()
COOKIE_SECURE = os.environ.get('CATCALL_COOKIE_SECURE', '').strip().lower() in ('1', 'true', 'yes')
SOUNDS.mkdir(parents=True, exist_ok=True)
DATA.mkdir(parents=True, exist_ok=True)

CFG_PATH = DATA / 'config.json'
LOG_PATH = DATA / 'play.log'
SECRET_PATH = DATA / 'secret'

DEFAULTS = {
    "enabled": False,
    "start": "09:00",
    "end": "18:00",
    "interval_min": 20,
    "interval_max": 45,
    "volume": 60,
    "bt_mac": "",
    "password": "",  # PBKDF2 hash, populated by CATCALL_ADMIN_PASSWORD on first run
    "sink": "",
}

EXT_OK = {'.wav', '.mp3', '.ogg', '.flac', '.m4a', '.aac', '.opus'}

SOUND_DESC = {
    'bird_chirp_1.wav': '鸟叫声 · 短促叽喳',
    'bird_chirp_2.wav': '鸟叫声 · 连续快鸣',
    'crinkle_1.wav': '塑料袋沙沙声',
    'mouse_squeak_1.wav': '老鼠吱吱声',
    'voice_1.wav': '“小猫，过来呀~”',
    'voice_2.wav': '“小猫，你在干嘛呢？”',
    'voice_3.wav': '“小猫，吃饭啦~”',
    'voice_4.wav': '“小猫，过来玩呀~”',
    'voice_5.wav': '“小猫，想你了~”',
    'voice_6.wav': '“小猫，出来晒太阳啦~”',
    'purr_sunbeam_long.wav': '呼噜暖阳（3:20）· 低缓稳定的呼噜，适合趴卧休息',
    'purr_rain_drift.wav': '呼噜微雨（3:30）· 轻缓呼噜伴着细雨，柔和放松',
    'bird_garden_long.wav': '晨间花园（3:00）· 忽远忽近的鸟鸣和微风，慢慢勾起好奇',
    'night_crickets_long.wav': '夏夜虫鸣（2:30）· 轻柔起伏的蟋蟀声，适合观察和发呆',
    'window_bird_watch.wav': '窗边鸟语（1:25）· 短促清脆、停顿自然的鸟鸣，抬头找声音',
    'mouse_leaves_hunt.wav': '落叶小鼠（1:10）· 细碎落叶沙沙，夹着几声轻吱，嗅探小剧场',
    'paper_crinkle_play.wav': '纸团沙沙（1:20）· 时轻时重、间断的纸声，勾起拨弄和扑玩',
    'feather_flutter_play.wav': '羽毛轻颤（1:00）· 忽快忽慢的柔软扑动声，追踪小游戏',
    'bell_ball_play.wav': '铃铛滚球（1:15）· 小铃铛轻轻滚动，清脆但不急促',
    'treat_rattle_play.wav': '零食罐轻摇（0:55）· 温和的颗粒轻碰与滚动，开饭的小期待',
}

_lock = threading.Lock()
_play_lock = threading.Lock()
_play_busy = False
_playing_name = ''
_play_proc = None
_play_cancel = threading.Event()
_state = {"next_play": 0}


def load_cfg():
    cfg = dict(DEFAULTS)
    if CFG_PATH.exists():
        try:
            cfg.update(json.loads(CFG_PATH.read_text(encoding='utf-8')))
        except Exception:
            pass
    return cfg


CFG = load_cfg()


def save_cfg():
    with _lock:
        tmp = CFG_PATH.with_name(CFG_PATH.name + '.tmp')
        tmp.write_text(json.dumps(CFG, ensure_ascii=False, indent=2), encoding='utf-8')
        try:
            os.chmod(tmp, 0o600)
        except Exception:
            pass
        os.replace(tmp, CFG_PATH)


PASSWORD_SCHEME = 'pbkdf2_sha256'
PASSWORD_ITERATIONS = 210_000


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        'sha256', str(password).encode('utf-8'), salt.encode('ascii'), PASSWORD_ITERATIONS).hex()
    return '%s$%d$%s$%s' % (PASSWORD_SCHEME, PASSWORD_ITERATIONS, salt, digest)


def verify_password(password, stored):
    if not stored:
        return False
    if stored.startswith(PASSWORD_SCHEME + '$'):
        try:
            _, iterations, salt, digest = stored.split('$', 3)
            actual = hashlib.pbkdf2_hmac(
                'sha256', str(password).encode('utf-8'), salt.encode('ascii'), int(iterations)).hex()
            return hmac.compare_digest(actual, digest)
        except Exception:
            return False
    # Legacy plaintext config: constant-time compare, then migrate to a hash below.
    return hmac.compare_digest(str(password), stored)


def _bootstrap_admin_password():
    """Initialize or migrate the login password without shipping any default secret."""
    stored = CFG.get('password') or ''
    initial = os.environ.pop('CATCALL_ADMIN_PASSWORD', '')
    if not stored and initial:
        CFG['password'] = hash_password(initial)
        save_cfg()
    elif stored and not stored.startswith(PASSWORD_SCHEME + '$'):
        CFG['password'] = hash_password(stored)
        save_cfg()
    if not CFG.get('password'):
        print('CatCall: no admin password configured. Set CATCALL_ADMIN_PASSWORD and restart.',
              file=sys.stderr, flush=True)


_bootstrap_admin_password()


def get_secret():
    if SECRET_PATH.exists():
        return SECRET_PATH.read_text().strip()
    s = secrets.token_hex(32)
    SECRET_PATH.write_text(s)
    os.chmod(SECRET_PATH, 0o600)
    return s


SECRET = get_secret()
AUTH_COOKIE = 'catcall_auth'


def auth_token():
    return hmac.new(SECRET.encode(), b'ok', hashlib.sha256).hexdigest()


def is_authed(request: Request) -> bool:
    return hmac.compare_digest(request.cookies.get(AUTH_COOKIE, ''), auth_token())


@asynccontextmanager
async def lifespan(_app):
    reschedule_next()
    threading.Thread(target=scheduler_loop, daemon=True).start()
    yield


app = FastAPI(title='CatCall', docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


# ---------------- audio / bluetooth helpers ----------------

def _run(cmd, timeout=20, **kw):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        r = subprocess.CompletedProcess(cmd, 124, '', 'timeout')
        return r


def _audio_cmd_prefix():
    """Run as this process's user, or via sudo as a configured desktop audio user."""
    if not AUDIO_USER:
        return []
    try:
        account = pwd.getpwnam(AUDIO_USER)
    except KeyError:
        print('CatCall: unknown CATCALL_AUDIO_USER=%r; using current user.' % AUDIO_USER,
              file=sys.stderr, flush=True)
        return []
    if account.pw_uid == os.getuid():
        return []
    runtime = '/run/user/%d' % account.pw_uid
    return ['sudo', '-n', '-u', AUDIO_USER, 'env',
            'XDG_RUNTIME_DIR=' + runtime,
            'HOME=' + account.pw_dir,
            'DBUS_SESSION_BUS_ADDRESS=unix:path=' + runtime + '/bus']


def pactl(*args, timeout=15):
    """Talk to the PulseAudio/PipeWire server that owns the speaker."""
    cmd = _audio_cmd_prefix() + ['pactl', *args]
    return _run(cmd, timeout=timeout)


def _terminate_play_process(proc):
    """Stop the paplay process group started for one playback."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.time() + 0.8
    while time.time() < deadline:
        if proc.poll() is not None:
            return
        time.sleep(0.02)
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def is_playing():
    with _play_lock:
        return bool(_play_busy)


def stop_playback():
    """Ask do_play to stop and terminate its paplay process immediately."""
    _play_cancel.set()
    with _play_lock:
        proc = _play_proc
        was_playing = bool(_play_busy)
    if proc is not None:
        _terminate_play_process(proc)
        deadline = time.time() + 2.0
        while time.time() < deadline and is_playing():
            time.sleep(0.02)
    return was_playing


def paplay(path, sink=None, timeout=600):
    """Run paplay without blocking SIGTERM; longer tracks need up to 10 minutes."""
    cmd = _audio_cmd_prefix() + ['paplay']
    if sink:
        cmd.append('--device=' + sink)
    cmd.append(str(path))
    global _play_proc
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, start_new_session=True)
    with _play_lock:
        _play_proc = proc
    try:
        if _play_cancel.is_set():
            _terminate_play_process(proc)
        try:
            out, err = proc.communicate(timeout=timeout)
            return subprocess.CompletedProcess(cmd, proc.returncode, out or '', err or '')
        except subprocess.TimeoutExpired:
            _terminate_play_process(proc)
            try:
                out, err = proc.communicate(timeout=1.0)
            except subprocess.TimeoutExpired:
                out, err = '', 'timeout'
            return subprocess.CompletedProcess(cmd, 124, out or '', ((err or '') + ' timeout').strip())
    finally:
        with _play_lock:
            if _play_proc is proc:
                _play_proc = None


def bt_info(mac):
    r = _run(['bluetoothctl', 'info', mac], timeout=10)
    out = (r.stdout or '') + (r.stderr or '')
    return 'Connected: yes' in out


def bt_connect(mac):
    r = _run(['bluetoothctl', 'connect', mac], timeout=30)
    out = (r.stdout or '') + (r.stderr or '')
    time.sleep(3)
    return ('Connection successful' in out) or bt_info(mac)


def find_bluez_sink():
    r = pactl('list', 'short', 'sinks')
    for line in (r.stdout or '').splitlines():
        parts = line.split('\t')
        if len(parts) >= 2 and 'bluez' in parts[1].lower():
            return parts[1]
    return ''


def apply_volume_level(level):
    """把音量立即应用到当前蓝牙音频输出；没有蓝牙 sink 时返回 False。"""
    sink = find_bluez_sink()
    if not sink:
        return False
    r = pactl('set-sink-volume', sink, '%d%%' % int(level))
    return r.returncode == 0


def log_play(ok, name, msg=''):
    line = "%s | %s | %s | %s\n" % (
        datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'OK' if ok else 'ERR', name, (msg or '').replace('\n', ' ')[:200])
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(line)
    except Exception:
        pass


def list_sounds():
    if not SOUNDS.exists():
        return []
    return sorted([p.name for p in SOUNDS.iterdir()
                   if p.is_file() and p.suffix.lower() in EXT_OK])


def do_play(name=None, claimed=False):
    """Play one sound. Runs the BT + pactl dance. Returns (ok, msg)."""
    global _play_busy, _playing_name
    if not claimed:
        with _play_lock:
            if _play_busy:
                return False, 'busy'
            _play_busy = True
            _playing_name = ''
            _play_cancel.clear()
    try:
        names = list_sounds()
        if not names:
            log_play(False, '-', 'no sounds')
            return False, '没有可播放的声音'
        if name and name in names:
            target = name
        else:
            target = random.choice(names)
        path = SOUNDS / target
        with _play_lock:
            _playing_name = target
        if _play_cancel.is_set():
            log_play(False, target, '手动停止')
            return False, '已手动停止'

        mac = (CFG.get('bt_mac') or '').strip()
        sink = None
        if mac:
            if not bt_info(mac):
                bt_connect(mac)
            if not bt_info(mac):
                log_play(False, target, 'bluetooth not connected (%s)' % mac)
                return False, '蓝牙音箱未连接'
            sink = find_bluez_sink()
            if sink:
                pactl('set-default-sink', sink)

        if _play_cancel.is_set():
            log_play(False, target, '手动停止')
            return False, '已手动停止'
        if sink:
            vol = int(CFG.get('volume', 60))
            pactl('set-sink-volume', sink, '%d%%' % vol)

        r = paplay(path, sink)
        if _play_cancel.is_set():
            log_play(False, target, '手动停止')
            return False, '已手动停止'
        ok = (r.returncode == 0)
        msg = '' if ok else ((r.stderr or r.stdout or 'play error').strip()[:180])
        log_play(ok, target, msg)
        return ok, msg
    finally:
        with _play_lock:
            _playing_name = ''
            _play_busy = False


def play_async(name=None):
    """Claim the player synchronously, then start it on a worker thread."""
    global _play_busy, _playing_name
    with _play_lock:
        if _play_busy:
            return False
        _play_busy = True
        _playing_name = ''
        _play_cancel.clear()
    t = threading.Thread(target=do_play, args=(name, True), daemon=True)
    t.start()
    return True


# ---------------- scheduler ----------------

def hhmm_to_min(s):
    try:
        h, m = str(s).split(':')
        return int(h) * 60 + int(m)
    except Exception:
        return 0


def in_window(now=None):
    now = now or datetime.now()
    n = now.hour * 60 + now.minute
    a = hhmm_to_min(CFG.get('start', '09:00'))
    b = hhmm_to_min(CFG.get('end', '18:00'))
    if a <= b:
        return a <= n < b
    return n >= a or n < b


def pick_interval():
    lo = max(1, int(CFG.get('interval_min', 20)))
    hi = max(lo, int(CFG.get('interval_max', 45)))
    return random.randint(lo * 60, hi * 60)


def next_window_start_epoch():
    """下一次时段开始的 epoch 时间。"""
    now = datetime.now()
    a = hhmm_to_min(CFG.get('start', '09:00'))
    h, m = divmod(a, 60)
    for d in (0, 1, 2):
        cand = (now + timedelta(days=d)).replace(hour=h, minute=m, second=0, microsecond=0)
        if cand > now:
            return cand.timestamp()
    return time.time() + 60


def ensure_next_play(now=None):
    """确保启用时始终有合理的下次播放时间；禁用时返回 0。"""
    now = time.time() if now is None else now
    if not CFG.get('enabled'):
        _state['next_play'] = 0
        return 0
    if in_window():
        if _state['next_play'] <= 0:
            _state['next_play'] = now + pick_interval()
    else:
        start = next_window_start_epoch()
        # 旧预约如果已落到下一个时段开始之前（例如休眠到了另一个时段），重新安排。
        if _state['next_play'] <= start:
            _state['next_play'] = start + pick_interval()
    return _state['next_play']


def reschedule_next():
    """设置发生变化后重新随机安排下一次播放。"""
    _state['next_play'] = 0
    return ensure_next_play()


def scheduler_loop():
    while True:
        try:
            time.sleep(5)
            now = time.time()
            if not CFG.get('enabled'):
                _state['next_play'] = 0
            elif in_window():
                if _state['next_play'] <= 0:
                    _state['next_play'] = now + pick_interval()
                if now >= _state['next_play']:
                    play_async()
                    _state['next_play'] = now + pick_interval()
            else:
                # 不在时段内也不显示“计算中”：安排到下一个时段开始之后。
                ensure_next_play(now)
        except Exception:
            time.sleep(5)


def tail_logs(n=30):
    if not LOG_PATH.exists():
        return []
    try:
        lines = LOG_PATH.read_text(encoding='utf-8', errors='ignore').splitlines()
        return lines[-n:][::-1]
    except Exception:
        return []


# ---------------- web ----------------

LOGIN_PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>猫咪陪伴音箱 · 登录</title>
<style>
body{margin:0;background:#0f1216;color:#e8eaed;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;display:flex;align-items:center;justify-content:center;min-height:100vh}
.box{background:#1a2027;padding:28px 24px;border-radius:16px;width:320px}
h1{font-size:18px;margin:0 0 18px;color:#ffb347}
input{width:100%;box-sizing:border-box;padding:12px;border-radius:10px;border:1px solid #333c47;background:#0f1216;color:#fff;font-size:16px}
button{width:100%;margin-top:14px;padding:12px;border:0;border-radius:10px;background:#ffb347;color:#1a1a1a;font-weight:700;font-size:15px;cursor:pointer}
.err{color:#ff6b6b;font-size:13px;margin-top:10px;min-height:18px}
</style></head><body>
<form class="box" method="post" action="/login">
<h1>🐱 猫咪陪伴音箱</h1>
<input name="password" type="password" placeholder="请输入密码" autofocus>
<button type="submit">进入</button>
<div class="err">{err}</div>
</form></body></html>"""


APP_PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CatCall · 猫咪陪伴音箱</title>
<style>
:root{--bg:#0f1216;--card:#1a2027;--fg:#e8eaed;--dim:#93a0ae;--acc:#ffb347;--ok:#3ecf8e;--err:#ff6b6b}
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;background:var(--bg);color:var(--fg);padding-bottom:40px}
.wrap{max-width:720px;margin:0 auto;padding:14px}
h1{font-size:20px;margin:10px 0 2px}
.sub{color:var(--dim);font-size:12px;margin-bottom:12px}
.card{background:var(--card);border-radius:14px;padding:14px 16px;margin-bottom:12px}
.card h2{font-size:14px;margin:0 0 10px;color:var(--acc);font-weight:600}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
button{background:#2b3540;color:var(--fg);border:0;border-radius:10px;padding:9px 13px;font-size:14px;cursor:pointer}
button.primary{background:var(--acc);color:#1a1a1a;font-weight:700}
button.danger{background:#4a2a2a;color:#ffb3b3}
button:disabled{opacity:.42;cursor:not-allowed}
input,select{background:#0f1216;color:#fff;border:1px solid #333c47;border-radius:9px;padding:8px 9px;font-size:14px}
label{font-size:13px;color:var(--dim)}
.kv{display:flex;justify-content:space-between;padding:5px 0;font-size:14px;border-bottom:1px dashed #2a323c}
.kv:last-child{border-bottom:0}
.v{font-weight:600}
.ok{color:var(--ok)}.err{color:var(--err)}
.switch{position:relative;display:inline-block;width:50px;height:28px}
.switch input{opacity:0;width:0;height:0}
.slider{position:absolute;cursor:pointer;top:0;left:0;right:0;bottom:0;background:#333c47;border-radius:28px;transition:.2s}
.slider:before{content:"";position:absolute;height:22px;width:22px;left:3px;bottom:3px;background:#fff;border-radius:50%;transition:.2s}
input:checked + .slider{background:var(--acc)}
input:checked + .slider:before{transform:translateX(22px)}
.sound{display:grid;grid-template-columns:minmax(0,0.95fr) minmax(0,1.4fr) auto;gap:8px;align-items:center;padding:8px 0;border-bottom:1px solid #232b33;font-size:13px}
.sound.head{color:var(--dim);font-size:11px;padding:2px 0 6px}
.sound button{padding:6px 10px;font-size:13px;white-space:nowrap}
.snd-name{overflow-wrap:anywhere}
.snd-desc{overflow-wrap:anywhere;line-height:1.4;color:#c8d0d9}
.log{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px;color:#aab4bf;white-space:pre-wrap;max-height:220px;overflow:auto}
.mini{font-size:12px;color:var(--dim)}
.mini.err{color:var(--err)}
</style></head><body>
<div class="wrap">
<h1>🐱 CatCall</h1>
<div class="sub">给小猫的声音小屋 · 定时随机陪伴，也能随时手动播放 · <a href="/logout" style="color:#93a0ae">退出</a></div>

<div class="card">
  <div class="row" style="justify-content:space-between">
    <div>
      <div style="font-size:16px;font-weight:600" id="stateText">…</div>
      <div class="mini" id="stateHint">加载中…</div>
    </div>
    <label class="switch"><input type="checkbox" id="enabled" onchange="toggle(this.checked)"><span class="slider"></span></label>
  </div>
  <div style="margin-top:10px">
    <div class="kv"><span>下次播放</span><span class="v" id="nextPlay">—</span></div>
    <div class="kv"><span>蓝牙音箱</span><span class="v" id="btState">—</span></div>
    <div class="kv"><span>正在播放</span><span class="v mini" id="playingNow">—</span></div>
    <div class="kv"><span>上次播放</span><span class="v mini" id="lastPlay">—</span></div>
  </div>
  <div class="row" style="margin-top:10px">
    <select id="quickSound"></select>
    <button class="primary" onclick="playNow()">▶ 立即播放</button>
    <button class="danger" id="stopBtn" onclick="stopPlay()" disabled>■ 停止播放</button>
    <button onclick="reconnect()">🔄 重连音箱</button>
  </div>
  <div class="mini" id="playMsg" style="margin-top:6px"></div>
</div>

<div class="card">
  <h2 style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap"><span>自动播放设置</span><span class="mini" id="settingsMsg">修改后自动保存</span></h2>
  <div class="row">
    <label>开始 <input type="time" id="start" onchange="saveSchedule()"></label>
    <label>结束 <input type="time" id="end" onchange="saveSchedule()"></label>
  </div>
  <div class="row" style="margin-top:8px">
    <label>间隔 <input type="number" id="imin" min="1" max="240" style="width:70px" onchange="saveSchedule()"> ~ <input type="number" id="imax" min="1" max="240" style="width:70px" onchange="saveSchedule()"> 分钟</label>
  </div>
  <div class="row" style="margin-top:8px">
    <label>音量 <input type="range" id="volume" min="0" max="100" oninput="document.getElementById('volval').textContent=this.value" onchange="commitVolume(this.value)"></label>
    <span id="volval">60</span>%
  </div>
  <div class="row" style="margin-top:10px">
    <label>蓝牙音箱 MAC <input type="text" id="btmac" placeholder="AA:BB:CC:DD:EE:FF" style="width:190px"></label>
    <button onclick="saveMac()">保存 MAC</button>
  </div>
</div>

<div class="card">
  <h2>声音库</h2>
  <div id="sounds"></div>
  <div class="row" style="margin-top:10px">
    <input type="file" id="upload" accept="audio/*" multiple>
    <button onclick="uploadSounds()">上传</button>
    <span class="mini" id="upMsg"></span>
  </div>
</div>

<div class="card">
  <h2>最近播放日志</h2>
  <div class="log" id="logs">…</div>
  <div class="row" style="margin-top:8px"><button onclick="loadLogs()">刷新</button></div>
</div>
</div>

<script>
function $(s){return document.querySelector(s)}
let st=null, initialized=false;
async function api(path, opts){
  const r = await fetch(path, opts);
  if(r.status===401){ location.href='/login'; throw new Error('401'); }
  return r.json();
}
function dayKey(d){ return d.getFullYear()+'/'+(d.getMonth()+1)+'/'+d.getDate(); }
function fmt(ts){
  if(!ts) return '—';
  const d=new Date(ts*1000), n=new Date();
  const tm=d.toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
  if(dayKey(d)===dayKey(n)) return tm;
  const tomorrow=new Date(n.getFullYear(),n.getMonth(),n.getDate()+1);
  if(dayKey(d)===dayKey(tomorrow)) return '明天 '+tm;
  return (d.getMonth()+1)+'月'+d.getDate()+'日 '+tm;
}
function fillSounds(sounds, descs){
  const box=$('#sounds');
  while(box.firstChild) box.removeChild(box.firstChild);
  if(!sounds.length){
    const empty=document.createElement('div'); empty.className='mini'; empty.textContent='还没有声音文件，先在下面上传。'; box.appendChild(empty);
  }else{
    const head=document.createElement('div'); head.className='sound head';
    ['声音文件','声音描述','操作'].forEach(function(t){ const c=document.createElement('span'); c.textContent=t; head.appendChild(c); });
    box.appendChild(head);
    sounds.forEach(function(s){
      const row=document.createElement('div'); row.className='sound';
      const name=document.createElement('span'); name.className='snd-name'; name.textContent=s;
      const desc=document.createElement('span'); desc.className='snd-desc'; desc.textContent=descs[s]||'自定义上传';
      const btn=document.createElement('button'); btn.textContent='播放'; btn.onclick=function(){ playNow(s); };
      row.append(name,desc,btn); box.appendChild(row);
    });
  }
  const sel=$('#quickSound'); const cur=sel.value;
  while(sel.firstChild) sel.removeChild(sel.firstChild);
  if(!sounds.length){
    const o=document.createElement('option'); o.value=''; o.textContent='（还没有声音）'; sel.appendChild(o);
  }else{
    sounds.forEach(function(s){ const o=document.createElement('option'); o.value=s; o.textContent=s+' · '+(descs[s]||'自定义上传'); sel.appendChild(o); });
    if(cur && sounds.indexOf(cur)>=0) sel.value=cur;
  }
}

async function refresh(){
  try{
    st = await api('/api/status');
    $('#stateText').textContent = st.enabled ? '自动模式：开启' : '自动模式：关闭';
    $('#stateHint').textContent = st.enabled ? ('时段 ' + st.start + '–' + st.end + '，间隔 ' + st.interval_min + '–' + st.interval_max + ' 分钟') : '点击右侧开关开启';
    $('#enabled').checked = st.enabled;
    $('#nextPlay').textContent = st.enabled ? (st.next_play ? fmt(st.next_play) : '计算中…') : '—';
    $('#btState').textContent = st.bt_connected ? '已连接 ✅' : (st.bt_mac ? '未连接' : '未配置');
    $('#btState').className = 'v ' + (st.bt_connected ? 'ok' : (st.bt_mac ? 'err' : ''));
    $('#playingNow').textContent = st.playing ? (st.playing_sound || '准备播放…') : '—';
    $('#stopBtn').disabled = !st.playing;
    $('#lastPlay').textContent = st.last_log || '—';
    if(!initialized){
      initialized = true;
      $('#start').value = st.start; $('#end').value = st.end;
      $('#imin').value = st.interval_min; $('#imax').value = st.interval_max;
      $('#volume').value = st.volume; $('#volval').textContent = st.volume;
      $('#btmac').value = st.bt_mac || '';
    }
    fillSounds(st.sounds, st.sound_descs||{});
  }catch(e){}
}
async function toggle(v){ st.enabled=v; await api('/api/toggle',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled:v})}); refresh(); }
async function playNow(name){
  const body={}; if(name) body.sound=name; else if($('#quickSound').value) body.sound=$('#quickSound').value;
  const j=await api('/api/play',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  if(j.busy){ $('#playMsg').textContent='正在播放中，先点“停止播放”再切换声音'; return; }
  if(!j.ok){ $('#playMsg').textContent='播放没有启动，请稍后再试'; return; }
  $('#playMsg').textContent='';
  $('#stopBtn').disabled=false;
  $('#playingNow').textContent=body.sound||'正在准备…';
  setTimeout(refresh,300);
}
async function stopPlay(){
  const btn=$('#stopBtn'); if(btn.disabled) return;
  btn.disabled=true;
  try{
    const j=await api('/api/stop',{method:'POST'});
    $('#playMsg').textContent = !j.was_playing ? '当前没有在播放' : (j.playing ? '正在停止…' : '已停止播放');
    await refresh();
    setTimeout(refresh,400);
    setTimeout(loadLogs,400);
  }catch(e){
    $('#playMsg').textContent='停止没有成功，请再试一次';
    await refresh();
  }
}
let settingsQueue=Promise.resolve();
function setSettingsMsg(text,bad){ const el=$('#settingsMsg'); el.textContent=text; el.className=bad?'mini err':'mini'; }
function queueSettings(patch, okText){
  settingsQueue=settingsQueue.catch(function(){}).then(async function(){
    setSettingsMsg('保存中…',false);
    const j=await api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(patch)});
    if(!j.ok) throw new Error(j.error||'保存失败');
    if(Object.prototype.hasOwnProperty.call(patch,'volume')){
      setSettingsMsg(j.volume_applied?'音量已生效 ✅':'音量已保存，音箱连接后生效',false);
    }else{
      setSettingsMsg(okText,false);
    }
    await refresh();
  }).catch(function(e){ setSettingsMsg(e.message||'保存失败',true); });
  return settingsQueue;
}
function validTime(v){ const p=(v||'').split(':'); return p.length===2 && p[0]!=='' && p[1].length===2 && +p[0]>=0 && +p[0]<=23 && +p[1]>=0 && +p[1]<=59; }
function saveSchedule(){
  const start=$('#start').value, end=$('#end').value;
  const lo=Number($('#imin').value), hi=Number($('#imax').value);
  if(!validTime(start)||!validTime(end)){ setSettingsMsg('请填写完整的开始和结束时间',true); return; }
  if(!Number.isInteger(lo)||!Number.isInteger(hi)||lo<1||hi>240){ setSettingsMsg('间隔请填 1–240 的整数分钟',true); return; }
  if(lo>hi){ setSettingsMsg('最短间隔不能大于最长间隔',true); return; }
  return queueSettings({start:start,end:end,interval_min:lo,interval_max:hi},'时段和间隔已保存，下次播放已更新');
}
function commitVolume(v){
  const n=Number(v);
  if(!Number.isInteger(n)||n<0||n>100){ setSettingsMsg('音量需在 0–100 之间',true); return; }
  $('#volval').textContent=n;
  return queueSettings({volume:n},'音量已保存');
}
async function saveMac(){ await api('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({bt_mac:$('#btmac').value.trim()})}); refresh(); }
async function reconnect(){ await api('/api/reconnect',{method:'POST'}); setTimeout(refresh,2000); }
async function uploadSounds(){ const f=$('#upload').files; if(!f.length) return; const fd=new FormData(); for(const x of f) fd.append('files',x); const r=await fetch('/api/sounds',{method:'POST',body:fd}); const j=await r.json(); $('#upMsg').textContent = j.ok ? ('已上传 '+j.count+' 个') : ('失败 '+j.error); refresh(); }
async function loadLogs(){ const j=await api('/api/logs'); $('#logs').textContent = j.logs.join('\\n') || '暂无记录'; }
refresh(); loadLogs(); setInterval(refresh, 5000);
</script></body></html>"""


def page_or_login(request: Request, body: str, status=200):
    if not is_authed(request):
        return RedirectResponse('/login', status_code=303)
    resp = HTMLResponse(body, status_code=status)
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@app.get('/', response_class=HTMLResponse)
def index(request: Request):
    return page_or_login(request, APP_PAGE)


@app.get('/login', response_class=HTMLResponse)
def login_page():
    resp = HTMLResponse(LOGIN_PAGE.replace('{err}', ''))
    resp.headers['Cache-Control'] = 'no-store'
    return resp


@app.get('/healthz')
def healthz():
    return {'ok': True}


@app.post('/login')
async def do_login(request: Request):
    form = await request.form()
    pw = str(form.get('password', ''))
    if verify_password(pw, CFG.get('password') or ''):
        resp = RedirectResponse('/', status_code=303)
        resp.set_cookie(AUTH_COOKIE, auth_token(), max_age=60 * 60 * 24 * 30,
                        httponly=True, samesite='lax', secure=COOKIE_SECURE)
        return resp
    return HTMLResponse(LOGIN_PAGE.replace('{err}', '密码不对，再试试'), status_code=401)


@app.get('/logout')
def logout():
    resp = RedirectResponse('/login', status_code=303)
    resp.delete_cookie(AUTH_COOKIE)
    return resp


def _time_value(value):
    m = re.fullmatch(r'(\d{1,2}):(\d{2})', str(value).strip())
    if not m:
        return None
    h, minute = int(m.group(1)), int(m.group(2))
    if h > 23 or minute > 59:
        return None
    return '%02d:%02d' % (h, minute)


def _int_in_range(value, lo, hi):
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
        if isinstance(value, float) and number != value:
            return None
    except Exception:
        return None
    if number < lo or number > hi:
        return None
    return number


@app.get('/api/status')
def api_status(request: Request):
    if not is_authed(request):
        return JSONResponse({'error': 'unauthorized'}, status_code=401)
    mac = (CFG.get('bt_mac') or '').strip()
    connected = bt_info(mac) if mac else False
    last = ''
    try:
        lines = tail_logs(1)
        last = lines[0] if lines else ''
    except Exception:
        pass
    sounds = list_sounds()
    with _play_lock:
        playing = bool(_play_busy)
        playing_sound = _playing_name if playing else ''
    return {
        'enabled': bool(CFG.get('enabled')),
        'start': CFG.get('start'), 'end': CFG.get('end'),
        'interval_min': CFG.get('interval_min'), 'interval_max': CFG.get('interval_max'),
        'volume': CFG.get('volume'),
        'bt_mac': mac, 'bt_connected': connected,
        'next_play': ensure_next_play(),
        'playing': playing, 'playing_sound': playing_sound,
        'sounds': sounds,
        'sound_descs': {s: SOUND_DESC.get(s, '自定义上传') for s in sounds},
        'last_log': last,
    }


@app.post('/api/toggle')
async def api_toggle(request: Request):
    if not is_authed(request):
        return JSONResponse({'error': 'unauthorized'}, status_code=401)
    try:
        body = await request.json()
        CFG['enabled'] = bool(body.get('enabled'))
    except Exception:
        CFG['enabled'] = not CFG.get('enabled')
    next_play = reschedule_next()
    save_cfg()
    return {'ok': True, 'enabled': CFG['enabled'], 'next_play': next_play}


@app.post('/api/settings')
async def api_settings(request: Request):
    if not is_authed(request):
        return JSONResponse({'error': 'unauthorized'}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({'ok': False, 'error': '请求格式不正确'}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({'ok': False, 'error': '请求格式不正确'}, status_code=400)

    updates = {}
    for k in ('start', 'end'):
        if k in body:
            value = _time_value(body[k])
            if value is None:
                return JSONResponse({'ok': False, 'error': '时间格式应为 HH:MM'}, status_code=400)
            updates[k] = value
    for k in ('interval_min', 'interval_max'):
        if k in body:
            value = _int_in_range(body[k], 1, 240)
            if value is None:
                return JSONResponse({'ok': False, 'error': '间隔必须是 1–240 的整数分钟'}, status_code=400)
            updates[k] = value
    if 'volume' in body:
        value = _int_in_range(body['volume'], 0, 100)
        if value is None:
            return JSONResponse({'ok': False, 'error': '音量必须是 0–100 的整数'}, status_code=400)
        updates['volume'] = value
    if 'bt_mac' in body:
        mac = str(body['bt_mac']).strip().upper()
        if mac and not re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}', mac):
            return JSONResponse({'ok': False, 'error': 'MAC 地址格式不正确'}, status_code=400)
        updates['bt_mac'] = mac

    effective_min = updates.get('interval_min', CFG.get('interval_min', 20))
    effective_max = updates.get('interval_max', CFG.get('interval_max', 45))
    if effective_min > effective_max:
        return JSONResponse({'ok': False, 'error': '最短间隔不能大于最长间隔'}, status_code=400)

    CFG.update(updates)
    if any(k in updates for k in ('start', 'end', 'interval_min', 'interval_max')):
        reschedule_next()
    save_cfg()
    volume_applied = None
    if 'volume' in updates:
        volume_applied = await asyncio.to_thread(apply_volume_level, CFG['volume'])
    return {
        'ok': True,
        'volume_applied': volume_applied,
        'next_play': _state['next_play'] if CFG.get('enabled') else 0,
        'settings': {k: CFG.get(k) for k in ('start', 'end', 'interval_min', 'interval_max', 'volume')},
    }


@app.post('/api/play')
async def api_play(request: Request):
    if not is_authed(request):
        return JSONResponse({'error': 'unauthorized'}, status_code=401)
    name = None
    try:
        body = await request.json()
        name = body.get('sound')
    except Exception:
        pass
    if not play_async(name):
        return {'ok': False, 'busy': True}
    return {'ok': True}


@app.post('/api/stop')
def api_stop(request: Request):
    if not is_authed(request):
        return JSONResponse({'error': 'unauthorized'}, status_code=401)
    was_playing = stop_playback()
    return {'ok': True, 'was_playing': was_playing, 'playing': is_playing()}


@app.post('/api/reconnect')
def api_reconnect(request: Request):
    if not is_authed(request):
        return JSONResponse({'error': 'unauthorized'}, status_code=401)
    mac = (CFG.get('bt_mac') or '').strip()
    if not mac:
        return {'ok': False, 'error': '未配置蓝牙音箱 MAC'}
    threading.Thread(target=lambda: bt_connect(mac), daemon=True).start()
    return {'ok': True}


def _safe_name(name):
    name = os.path.basename(name or '')
    name = re.sub(r'[^0-9A-Za-z_.\u4e00-\u9fff-]', '_', name)
    stem, ext = os.path.splitext(name)
    if ext.lower() not in EXT_OK:
        return ''
    if not stem:
        return ''
    return (stem[:60] + ext.lower())


@app.post('/api/sounds')
async def api_upload(request: Request, files: list[UploadFile] = File(...)):
    if not is_authed(request):
        return JSONResponse({'error': 'unauthorized'}, status_code=401)
    count = 0
    for f in files:
        n = _safe_name(f.filename or '')
        if not n:
            continue
        try:
            content = await f.read()
            (SOUNDS / n).write_bytes(content)
            os.chmod(SOUNDS / n, 0o644)
            count += 1
        except Exception:
            pass
    return {'ok': count > 0, 'count': count}


@app.get('/api/logs')
def api_logs(request: Request):
    if not is_authed(request):
        return JSONResponse({'error': 'unauthorized'}, status_code=401)
    return {'logs': tail_logs(30)}


if __name__ == '__main__':
    uvicorn.run(app, host=HOST, port=PORT, log_level='warning')
