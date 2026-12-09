@echo off
rem Inicia o Studio aceitando acessos de outros aparelhos da rede local
rem (os outros diretores abrem http://IP-DESTA-MAQUINA:8000).
call "%~dp0Iniciar Studio.bat" --host 0.0.0.0
