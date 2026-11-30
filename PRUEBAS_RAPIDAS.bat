@echo off
cd /d "%~dp0"
if not exist evidencias mkdir evidencias
where py >nul 2>nul
if %errorlevel%==0 (set "PY=py -3") else (set "PY=python")
%PY% -m unittest -v test_misky > evidencias\pruebas_http.txt 2>&1
type evidencias\pruebas_http.txt
%PY% analisis_estatico.py
%PY% autocuracion.py
%PY% pruebas_carga.py
pause
