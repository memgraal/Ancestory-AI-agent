@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv || goto fail
  .venv\Scripts\python.exe -m pip install -e . || goto fail
)
if not exist "web\node_modules\vite\bin\vite.js" (
  call npm.cmd --prefix web ci || goto fail
)
if exist ".venv\Lib\site-packages\playwright\driver\node.exe" set "PATH=%CD%\.venv\Lib\site-packages\playwright\driver;%PATH%"
pushd web
node node_modules\typescript\bin\tsc --noEmit || goto fail
node node_modules\vite\bin\vite.js build || goto fail
popd
echo Open http://127.0.0.1:8765/ in your browser
.venv\Scripts\python.exe -X utf8 -m ancestory.web %*
if errorlevel 1 goto fail
exit /b
:fail
echo Start failed. Check Python, Git, Node.js and dependencies in README.md.
pause
exit /b 1
