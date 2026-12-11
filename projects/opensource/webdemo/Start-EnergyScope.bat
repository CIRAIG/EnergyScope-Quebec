@echo off
cd /d "%~dp0"
if exist "..\..\..\.venv312\Scripts\pythonw.exe" (start "" "..\..\..\.venv312\Scripts\pythonw.exe" launch.py) else (start "" pythonw launch.py)
