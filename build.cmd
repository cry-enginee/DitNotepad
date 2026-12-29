@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
set "DIT_X64=D:\project\dit\runtime\distribuild\bin\dit-win-x64-jit.exe"
set "DIT_X86=D:\project\dit\runtime\distribuild\bin\dit-win-x86.exe"
if not exist "%DIT_X64%" set "DIT_X64=D:\project\dit\runtime\build\dit-win-x64-jit.exe"
if not exist "%DIT_X86%" set "DIT_X86=D:\project\dit\runtime\build\dit-win-x86.exe"

if not exist "%DIT_X64%" (
    echo [DitNotepad] Cannot find dit-win-x64-jit.exe
    exit /b 1
)
if not exist "%DIT_X86%" (
    echo [DitNotepad] Cannot find dit-win-x86.exe
    exit /b 1
)

cd /d "%SCRIPT_DIR%"
if not exist "dist" mkdir "dist"

echo [DitNotepad] Building Win x64 (win-x64-jit)...
"%DIT_X64%" build main.aardio --target win-x64-jit --out dist\DitNotepad-x64.exe
if %ERRORLEVEL% NEQ 0 exit /b %ERRORLEVEL%

echo [DitNotepad] Building Win x86 (win-x86)...
"%DIT_X86%" build main.aardio --target win-x86 --out dist\DitNotepad-x86.exe
if %ERRORLEVEL% NEQ 0 exit /b %ERRORLEVEL%

if not exist "dist\assets\native\x64" mkdir "dist\assets\native\x64"
if not exist "dist\assets\native\x86" mkdir "dist\assets\native\x86"
if not exist "dist\plugins\sample-word-stats" mkdir "dist\plugins\sample-word-stats"
copy /Y "assets\native\x64\pcre2-8.dll" "dist\assets\native\x64\pcre2-8.dll" >nul
copy /Y "assets\native\x86\pcre2-8.dll" "dist\assets\native\x86\pcre2-8.dll" >nul
copy /Y "plugins\sample-word-stats\plugin.json" "dist\plugins\sample-word-stats\plugin.json" >nul
copy /Y "plugins\sample-word-stats\main.aardio" "dist\plugins\sample-word-stats\main.aardio" >nul

echo [DitNotepad] Dual-arch standalone EXEs and PCRE2 DLLs built successfully:
echo   - %SCRIPT_DIR%dist\DitNotepad-x64.exe
echo   - %SCRIPT_DIR%dist\DitNotepad-x86.exe
