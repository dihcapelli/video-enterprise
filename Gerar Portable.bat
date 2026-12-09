@echo off
setlocal
chcp 65001 >nul
title Studio 16-bit - Gerar versao portatil
cd /d "%~dp0"
echo.
echo  Este passo baixa um Python portatil ^(~30 MB^) para runtime\python
echo  e instala as dependencias. Precisa de internet so desta vez.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\build_portable.ps1" %*
if errorlevel 1 (
    echo.
    echo  Falhou. Verifique a conexao e tente de novo.
    pause
    exit /b 1
)
echo.
pause
