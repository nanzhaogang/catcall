#!/usr/bin/env python3
"""Optional: generate six short, cat-directed voice clips with edge-tts.

Requirements: pip install edge-tts, plus ffmpeg on PATH. Network access is needed
for the online neural voices. All clips are written locally; no audio is uploaded
by CatCall. Personalize the greeting with --cat-name (default: 小猫).
"""
import argparse
import asyncio
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def phrases(name):
    return [
        ('zh-CN-XiaoxiaoNeural', f'{name}，过来呀~', 'voice_1.wav'),
        ('zh-CN-XiaoxiaoNeural', f'小{name}，你在干嘛呢？', 'voice_2.wav'),
        ('zh-CN-XiaoxiaoNeural', f'{name}，吃饭啦~', 'voice_3.wav'),
        ('zh-CN-XiaoyiNeural', f'{name}，过来玩呀~', 'voice_4.wav'),
        ('zh-CN-XiaoyiNeural', f'小{name}，想你了~', 'voice_5.wav'),
        ('zh-CN-XiaoxiaoNeural', f'{name}，出来晒太阳啦~', 'voice_6.wav'),
    ]


async def generate(out_dir, cat_name):
    try:
        import edge_tts
    except ImportError:
        raise SystemExit('Missing optional dependency: pip install edge-tts')
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise SystemExit('ffmpeg was not found on PATH.')
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='catcall-tts-') as tmp:
        for voice, text, filename in phrases(cat_name):
            mp3 = Path(tmp) / filename.replace('.wav', '.mp3')
            target = out_dir / filename
            try:
                await edge_tts.Communicate(text, voice).save(str(mp3))
                subprocess.run([ffmpeg, '-nostdin', '-y', '-loglevel', 'error', '-i', str(mp3),
                                '-ar', '44100', '-ac', '1', '-c:a', 'pcm_s16le',
                                str(target)], check=True)
                print('OK ', target.name, '—', text)
            except Exception as exc:
                print('ERR', filename, exc)


def main():
    default_out = os.environ.get('CATCALL_SOUNDS_DIR') or str(
        Path(__file__).resolve().parent.parent / 'sounds')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out_dir', nargs='?', default=default_out)
    parser.add_argument('--cat-name', default='小猫', help='your cat\'s name in the clips')
    args = parser.parse_args()
    asyncio.run(generate(Path(args.out_dir), args.cat_name.strip() or '小猫'))


if __name__ == '__main__':
    main()
