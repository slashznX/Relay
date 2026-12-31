@echo off
python.exe -B -u "%~dp0server.py" stop
exit /b %errorlevel%
