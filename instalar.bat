@echo off
chcp 65001 >nul
title Instalação do sistema
cd /d "%~dp0"
set "PY="
py -3.12 -c "print()" >nul 2>&1 && set "PY=py -3.12"
if not defined PY py -3 -c "print()" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "print()" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo O Python não foi encontrado. Instale o Python 3.12 e marque "Add Python to PATH".
  pause
  exit /b 1
)
if not exist ".venv\Scripts\pythonw.exe" (
  echo Preparando o sistema pela primeira vez...
  %PY% -m venv .venv || goto erro
)
echo Instalando os componentes...
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check --upgrade pip
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt || goto erro
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0criar_atalho.ps1" || goto erro
echo.
echo Pronto. Use o atalho na área de trabalho para abrir o sistema.
echo.
pause
exit /b 0
:erro
echo.
echo Não foi possível concluir a instalação. Verifique a conexão com a internet e rode de novo.
echo.
pause
exit /b 1
