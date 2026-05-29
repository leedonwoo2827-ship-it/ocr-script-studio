@echo off
chcp 65001 >nul
setlocal
REM 한글 콘솔 출력 + 진행 로그
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

where python >nul 2>nul
if errorlevel 1 (
  echo [오류] Python이 없습니다. 먼저 setup.bat 을 실행하세요.
  pause & exit /b 1
)

echo ============================================================
echo   대본 스튜디오 실행 중...  http://127.0.0.1:7861
echo   (이 창에 OCR / 대본 생성 진행 로그가 실시간 표시됩니다)
echo   종료하려면 이 창에서 Ctrl + C
echo ============================================================
echo.

REM stdout/stderr를 이 콘솔에 그대로 출력 -> 진행상황 보임. 앱이 브라우저 자동 오픈.
python "%~dp0tools\studio_app.py"

pause
endlocal
