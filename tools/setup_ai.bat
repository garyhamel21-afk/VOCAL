@echo off
chcp 65001 >nul
cd /d "%~dp0.."
title VOCAL AI 분리 환경 설치
where python >nul 2>nul
if errorlevel 1 (
  echo [!] 파이썬이 없습니다. https://www.python.org 에서 설치하세요.
  pause
  exit /b 1
)
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo [!] ffmpeg 가 없습니다. 터미널에서  winget install Gyan.FFmpeg  로 설치하세요.
  pause
  exit /b 1
)
echo [1/2] 전용 파이썬 환경을 만듭니다 ^(.sep\venv^)...
if not exist ".sep\venv\Scripts\python.exe" python -m venv .sep\venv
echo [2/2] Demucs 와 필요한 패키지를 내려받습니다 ^(약 1GB, 5~10분^)...
".sep\venv\Scripts\python.exe" -m pip install --upgrade pip
".sep\venv\Scripts\python.exe" -m pip install demucs==4.1.0 numpy
if errorlevel 1 (
  echo.
  echo [!] 설치 실패. 위의 에러 메시지를 확인하세요.
) else (
  echo.
  echo [OK] 설치 완료. 이제 VOCAL 폴더의 AI분리_시작.bat 을 실행하세요.
)
pause
