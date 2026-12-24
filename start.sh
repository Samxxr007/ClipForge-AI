#!/bin/sh
set -eu
cd "$(dirname "$0")"
command -v ffmpeg >/dev/null
command -v ffprobe >/dev/null
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
[ -f config.json ] || cp config.example.json config.json
exec .venv/bin/python app.py
