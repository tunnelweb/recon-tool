@echo off
REM builds recon tool into a single standalone .exe (windows only).
REM run this by double-clicking it, or from cmd inside this folder.

echo Installing dependencies...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo FAILED installing requirements.txt - see errors above.
    pause
    exit /b 1
)

python -m pip install pyinstaller
if errorlevel 1 (
    echo.
    echo FAILED installing pyinstaller - see errors above.
    pause
    exit /b 1
)

echo.
echo clearing out the last build, a stale cache is usually why the exe says module not found...
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"
if exist "RSeconTool.spec" del /q "RSeconTool.spec"

echo.
echo Building RSeconTool.exe ...
python -m PyInstaller --onefile --windowed --name RSeconTool ^
    --icon assets\icon.ico ^
    --add-data "assets;assets" ^
    --hidden-import=dns.resolver ^
    --hidden-import=dns.rdatatype ^
    --hidden-import=PIL._tkinter_finder ^
    --collect-submodules=modules ^
    gui.py

if errorlevel 1 (
    echo.
    echo BUILD FAILED - see the errors above for what went wrong.
    pause
    exit /b 1
)

if not exist "dist\RSeconTool.exe" (
    echo.
    echo Build reported success but dist\RSeconTool.exe is missing - something's wrong.
    pause
    exit /b 1
)

echo.
echo Portable exe done: dist\RSeconTool.exe
echo (you can already move that one file anywhere and double-click it - no install needed)

echo.
echo Looking for Inno Setup to build a proper installer...

REM %ProgramFiles(x86)% has real parentheses in the variable name, so
REM using it straight inside an if (...) block breaks the parser on the
REM ")" after "x86". copy it to a plain variable first and its fine.
set "PF86=%ProgramFiles(x86)%"
set "PF64=%ProgramFiles%"
set "ISCC="

where ISCC.exe >nul 2>nul
if %errorlevel%==0 set "ISCC=ISCC.exe"

if not defined ISCC if exist "%PF86%\Inno Setup 6\ISCC.exe" set "ISCC=%PF86%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%PF64%\Inno Setup 6\ISCC.exe" set "ISCC=%PF64%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"

if not defined ISCC (
    echo.
    echo Couldn't find ISCC.exe in the usual spots. Checked:
    echo   - ISCC.exe on PATH
    echo   - %PF86%\Inno Setup 6\ISCC.exe
    echo   - %PF64%\Inno Setup 6\ISCC.exe
    echo   - %LocalAppData%\Programs\Inno Setup 6\ISCC.exe
    echo.
    echo If it's installed somewhere else, either add its folder to PATH,
    echo or open installer.iss directly in the Inno Setup Compiler and hit
    echo Build - that skips this detection step entirely.
    echo.
    echo Get Inno Setup free from https://jrsoftware.org/isdl.php if you
    echo don't have it yet.
    pause
    exit /b 0
)

echo Found Inno Setup at: %ISCC%
echo Building the installer...
if exist "installer_output" rmdir /s /q "installer_output"
"%ISCC%" installer.iss
if errorlevel 1 (
    echo.
    echo Installer build FAILED - see the errors above. The portable exe at
    echo dist\RSeconTool.exe still works fine though.
    pause
    exit /b 1
)

echo.
echo Done. You've got two options now:
echo   - Portable:  dist\RSeconTool.exe
echo   - Installer: installer_output\RSeconTool-Setup.exe
pause
