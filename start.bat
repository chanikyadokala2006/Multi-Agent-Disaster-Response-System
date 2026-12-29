@echo off
rem Starts the whole prototype on this computer. First run installs what it needs (a few minutes).
rem To save an AI key: start.bat key
setlocal
cd /d "%~dp0"

set "PY="
for %%V in (3.14 3.13 3.12 3.11) do if not defined PY py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
if not defined PY python -c "import sys; sys.exit(sys.version_info[:2] in [(3, n) for n in range(11)])" >nul 2>&1 && set "PY=python"
if not defined PY echo Python 3.11 or newer is needed. Install it from https://www.python.org/downloads/ and run this again.& goto failed

if exist frontend\dist\index.html goto python
where npm >nul 2>&1
if errorlevel 1 echo The website is not built yet. Install Node.js from https://nodejs.org/ and run this again.& goto failed
echo Building the website. This is only needed once.
pushd frontend
call npm ci --no-fund --no-audit
if errorlevel 1 popd & goto failed
call npm run build
if errorlevel 1 popd & goto failed
popd

:python
set "VPY=backend\.venv\Scripts\python.exe"
if not exist %VPY% %PY% -m venv backend\.venv
if not exist %VPY% echo Python could not make its environment.& goto failed
%VPY% -m pip install -q --disable-pip-version-check -r backend\requirements.txt
if errorlevel 1 goto failed

if /i "%~1"=="key" %VPY% scripts\ai_key.py & goto done

if not defined PORT set "PORT=8000"
echo Open http://localhost:%PORT% in your browser. Press Control+C here to stop.
cd backend
.venv\Scripts\python.exe -m uvicorn app.main:app --port %PORT%
goto done

:failed
echo Something went wrong. Read the message above.
pause
exit /b 1

:done
if /i "%~1"=="key" pause
exit /b %errorlevel%
