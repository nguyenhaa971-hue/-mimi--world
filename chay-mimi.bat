@echo off
setlocal
cd /d "%~dp0"
title MIMI WORLD
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY goto nopython
%PY% -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if errorlevel 1 goto nopython
if not exist ".venv\Scripts\python.exe" (
  echo Dang cai dat lan dau, mat vai phut...
  %PY% -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r backend\requirements.txt
if errorlevel 1 goto failed
echo.
echo MIMI WORLD dang chay tai http://127.0.0.1:8000
echo Giu cua so nay mo trong khi dung web. Dong cua so de tat.
echo.
start "" /min cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000"
".venv\Scripts\python.exe" -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
pause
exit /b
:nopython
echo Can Python 3.10 tro len. Tai tai https://www.python.org/downloads/
echo Khi cai, nho danh dau o "Add python.exe to PATH", roi mo lai tep nay.
pause
exit /b 1
:failed
echo Cai dat chua xong. Kiem tra mang roi mo lai tep nay.
pause
exit /b 1
