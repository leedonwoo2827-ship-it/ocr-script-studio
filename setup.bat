@echo off
chcp 65001 >nul
setlocal
echo ============================================================
echo   대본 스튜디오 SETUP  (PDF -^> OCR -^> 로컬 LLM 다큐 대본)
echo ============================================================
echo.

REM --- 1) Python 확인 ---
where python >nul 2>nul
if errorlevel 1 (
  echo [오류] Python을 찾을 수 없습니다. https://www.python.org 에서 3.10+ 설치 후 다시 실행하세요.
  pause & exit /b 1
)
echo [1/3] Python 확인:
python --version
echo.

REM --- 2) 의존성 설치 (paddle 버전 핀 고정) ---
echo [2/3] 의존성 설치 중... (paddle 3.0.0 / paddleocr 3.5.0 / paddlex 3.5.2)
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo [오류] pip 설치 실패. 위 메시지를 확인하세요.
  pause & exit /b 1
)
echo.

REM --- 3) Ollama 확인 + 모델 받기 ---
echo [3/3] Ollama 확인...
where ollama >nul 2>nul
if errorlevel 1 (
  echo [경고] Ollama가 없습니다. https://ollama.com 에서 설치하세요. ^(대본 생성에 필요^)
) else (
  ollama --version
  echo   - qwen2.5:14b 내려받기 ^(품질 우선, 약 9GB^)...
  ollama pull qwen2.5:14b
  echo   - gemma2:9b 내려받기 ^(속도 우선, 8GB VRAM에 적합^)...
  ollama pull gemma2:9b
)
echo.
echo ============================================================
echo   설치 완료!  run.bat 을 실행하면 브라우저로 앱이 열립니다.
echo ============================================================
pause
endlocal
