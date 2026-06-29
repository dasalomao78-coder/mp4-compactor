@echo off
python "%~dp0compactor.py"
if %errorlevel% neq 0 (
    echo.
    echo Erro ao iniciar. Verifique se Python esta instalado.
    pause
)
