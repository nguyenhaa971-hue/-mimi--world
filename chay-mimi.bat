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
rem Tep nay co the bi thay khi cap nhat, nen lenh chay va lenh thoat phai nam tren cung mot dong
%PY% khoi-dong.py %* & exit /b
:nopython
echo Can Python 3.10 tro len. Tai tai https://www.python.org/downloads/
echo Khi cai, nho danh dau o "Add python.exe to PATH", roi mo lai tep nay.
pause
exit /b 1
