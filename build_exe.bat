@echo off
cd /d %~dp0
call .venv\Scripts\activate
pip install pyinstaller
pyinstaller --noconfirm --windowed --name EduPulse main.py
echo Готово: dist\EduPulse\EduPulse.exe
