@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (set "PY=py -3") else (set "PY=python")
%PY% -m pip install playwright coverage
if errorlevel 1 goto end
%PY% -m playwright install chromium
if errorlevel 1 goto end
%PY% pruebas_navegador.py
%PY% -m coverage run --branch --source=app -m unittest -v test_misky
%PY% -m coverage report --fail-under=85 > evidencias\cobertura.txt
type evidencias\cobertura.txt
:end
pause
