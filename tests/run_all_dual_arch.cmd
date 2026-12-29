@echo off
setlocal enabledelayedexpansion
set "SCRIPT_DIR=%~dp0"
set "ROOT=%SCRIPT_DIR%.."
set "DIT_X64=D:\project\dit\runtime\distribuild\bin\dit-win-x64-jit.exe"
set "DIT_X86=D:\project\dit\runtime\distribuild\bin\dit-win-x86.exe"
if not exist "%DIT_X64%" set "DIT_X64=D:\project\dit\runtime\build\dit-win-x64-jit.exe"
if not exist "%DIT_X86%" set "DIT_X86=D:\project\dit\runtime\build\dit-win-x86.exe"

cd /d "%ROOT%"
set "FAILED=0"

for %%T in (tests\test_p*.aardio) do (
    echo === [x64] %%T ===
    "%DIT_X64%" "%%T"
    if !ERRORLEVEL! NEQ 0 (
        echo [FAIL][x64] %%T
        set "FAILED=1"
    )
    echo === [x86] %%T ===
    "%DIT_X86%" "%%T"
    if !ERRORLEVEL! NEQ 0 (
        echo [FAIL][x86] %%T
        set "FAILED=1"
    )
)

if !FAILED! NEQ 0 (
    echo [GATE FAILED] One or more dual-arch tests failed!
    exit /b 1
)
echo [GATE PASSED] All dual-arch (Win x64 + Win x86) tests passed!
exit /b 0
