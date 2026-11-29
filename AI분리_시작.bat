@echo off
chcp 65001 >nul
cd /d "%~dp0"
title VOCAL AI 분리 도우미
if not exist ".sep\venv\Scripts\python.exe" (
  echo [!] AI 분리 환경이 아직 없습니다.
  echo     tools\setup_ai.bat 을 먼저 실행하세요. ^(약 1GB 내려받기, 5~10분^)
  pause
  exit /b 1
)
".sep\venv\Scripts\python.exe" -X utf8 -W ignore tools\sep_server.py
echo.
echo 도우미가 종료되었습니다.
pause
