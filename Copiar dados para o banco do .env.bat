@echo off
setlocal EnableExtensions
chcp 65001 >nul
title Studio 16-bit - copiar dados para o banco do .env
cd /d "%~dp0"

rem Copia data\studio.db (SQLite local) para o banco definido em DATABASE_URL no arquivo .env
rem (ex.: Supabase). Rode UMA vez, antes de iniciar o Studio apontando para o novo banco.

set "PY=%~dp0runtime\python\python.exe"
if not exist "%PY%" set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" tools\migrar_banco.py %*
echo.
pause
