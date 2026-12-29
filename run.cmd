@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
set "DIT_X64=D:\project\dit\runtime\distribuild\bin\dit-win-x64-jit.exe"
if not exist "%DIT_X64%" set "DIT_X64=D:\project\dit\runtime\build\dit-win-x64-jit.exe"
cd /d "%SCRIPT_DIR%"
"%DIT_X64%" main.aardio %*
