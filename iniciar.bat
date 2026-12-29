@echo off
rem Abre o simulador. Na primeira vez cria o ambiente Python e instala as dependencias.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Preparando o ambiente pela primeira vez...
    py -3 -m venv .venv || python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :erro
)
".venv\Scripts\python.exe" -m simulador
if errorlevel 1 goto :erro
exit /b 0

:erro
echo.
echo Algo deu errado. Veja a mensagem acima.
pause
exit /b 1
