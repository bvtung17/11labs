@echo off
rem Chay app ElevenLabs tu source. Lan dau: tu tao .venv va cai thu vien.
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" (
    echo Lan dau chay: dang tao moi truong Python va cai thu vien...
    python -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :error
)

if not exist "config\accounts.json" (
    echo Chua co config\accounts.json: mo app roi bam "Config..." de them tai khoan.
)

rem pythonw: mo app khong kem cua so console.
start "" ".venv\Scripts\pythonw.exe" "src\main.py"
exit /b 0

:error
echo.
echo Khong cai dat duoc. Kiem tra da cai Python 3.11+ va co mang internet.
pause
exit /b 1
