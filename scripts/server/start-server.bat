@echo off
python.exe -B -u "%~dp0server.py" start
exit /b %errorlevel%
