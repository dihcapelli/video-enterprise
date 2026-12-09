@echo off
setlocal EnableExtensions
chcp 65001 >nul
title Studio 16-bit
cd /d "%~dp0"

rem ============================================================
rem  Studio 16-bit - lancador para Windows
rem  1) Usa o Python portatil em runtime\python (se existir)
rem  2) Senao, usa o Python instalado no sistema (cria .venv)
rem ============================================================

set "PORTABLE=%~dp0runtime\python\python.exe"
if exist "%PORTABLE%" (
    set "PY=%PORTABLE%"
    goto :run
)

rem --- Sem runtime portatil: procura Python instalado (3.11+) ---
set "SYSPY="
where py >nul 2>&1 && (py -3 -c "import sys; sys.exit(0 if sys.version_info>=(3,11) else 1)" >nul 2>&1 && set "SYSPY=py -3")
if not defined SYSPY (
    where python >nul 2>&1 && (python -c "import sys; sys.exit(0 if sys.version_info>=(3,11) else 1)" >nul 2>&1 && set "SYSPY=python")
)
if not defined SYSPY (
    echo.
    echo  Nenhum Python 3.11+ encontrado e o modo portatil ainda nao foi gerado.
    echo.
    echo  Opcao 1 ^(recomendada^): execute "Gerar Portable.bat" uma vez ^(precisa de internet^).
    echo           Depois disso esta pasta roda em qualquer Windows, sem instalar nada.
    echo  Opcao 2: instale o Python em https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Criando ambiente local ^(.venv^)...
    %SYSPY% -m venv .venv || goto :fail
)
set "PY=%~dp0.venv\Scripts\python.exe"
fc /b requirements.txt ".venv\requirements.installed" >nul 2>&1
if errorlevel 1 (
    echo Instalando dependencias ^(somente na primeira vez^)...
    "%PY%" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :fail
    copy /y requirements.txt ".venv\requirements.installed" >nul
)

:run
"%PY%" run.py --open %*
if errorlevel 1 goto :fail
exit /b 0

:fail
echo.
echo  Ocorreu um erro. Veja as mensagens acima.
pause
exit /b 1
