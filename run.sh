#!/usr/bin/env bash
set -e
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
echo "대본 스튜디오 실행 중... http://127.0.0.1:7861 (Ctrl+C 종료)"
python3 "$(dirname "$0")/tools/studio_app.py"
