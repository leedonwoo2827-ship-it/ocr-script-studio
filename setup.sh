#!/usr/bin/env bash
set -e
echo "============================================================"
echo "  대본 스튜디오 SETUP"
echo "============================================================"

command -v python3 >/dev/null 2>&1 || { echo "[오류] python3 없음 (3.10+ 필요)"; exit 1; }
echo "[1/3] $(python3 --version)"

echo "[2/3] 의존성 설치 (paddle 3.0.0 / paddleocr 3.5.0 / paddlex 3.5.2)..."
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt

echo "[3/3] Ollama 확인..."
if command -v ollama >/dev/null 2>&1; then
  ollama --version
  ollama pull qwen2.5:14b
  ollama pull gemma2:9b
else
  echo "[경고] Ollama 없음 -> https://ollama.com 설치 필요"
fi
echo "설치 완료! ./run.sh 실행"
