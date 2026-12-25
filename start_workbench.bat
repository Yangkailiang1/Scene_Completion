@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
set "PY=.\runtime\python\python.exe"
if not exist "%PY%" (
  echo Extract the complete Scene_completion_v2-win64-offline.zip first.
  goto failed
)
if /i "%~1"=="--repair" (
  "%PY%" -X utf8 -m tools.windows_offline --repair
  if errorlevel 1 goto failed
  goto done
)
if /i "%~1"=="--check" (
  "%PY%" -X utf8 -m tools.windows_offline --verify
  if errorlevel 1 goto failed
  goto done
)
"%PY%" -X utf8 -m tools.windows_offline
if errorlevel 1 goto failed
echo Open http://127.0.0.1:8765/ in a browser. Stop with Ctrl+C.
"%PY%" -X utf8 -m workbench
if errorlevel 1 goto failed
:done
popd
exit /b 0
:failed
echo Startup failed. See README_WINDOWS.txt. No network install will be attempted.
if "%~1"=="" pause
popd
exit /b 1
