#!/usr/bin/env python3
"""Reset the CatCall web password. Run with the same CATCALL_HOME as the service.

Example: sudo CATCALL_HOME=/opt/catcall /opt/catcall/.venv/bin/python \\
             /opt/catcall/tools/set_password.py
"""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app


def main():
    if len(sys.argv) > 1:
        raise SystemExit('Passwords are read from a prompt, not command-line arguments.')
    first = getpass.getpass('New CatCall password (at least 8 characters): ')
    if len(first) < 8:
        raise SystemExit('Password must contain at least 8 characters.')
    second = getpass.getpass('Repeat password: ')
    if first != second:
        raise SystemExit('Passwords do not match.')
    app.CFG['password'] = app.hash_password(first)
    app.save_cfg()
    print('Password updated in', app.CFG_PATH, '— restart catcall to be safe.')


if __name__ == '__main__':
    main()
