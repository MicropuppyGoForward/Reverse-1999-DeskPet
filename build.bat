@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0"

echo [1/4] Cleaning old build...
taskkill /F /IM QtWebEngineProcess.exe >nul 2>&1
taskkill /F /IM Reverse1999_Pet.exe >nul 2>&1
taskkill /F /IM python.exe >nul 2>&1

if exist build rd /s /q build
if exist dist rd /s /q dist

set DISTPATH=dist
if exist dist (
    echo [WARN] dist folder is locked by another process.
    echo [WARN] Building into build_out instead. Close Explorer/antivirus preview and rerun to use dist.
    set DISTPATH=build_out
    if exist build_out rd /s /q build_out
)

where pyinstaller >nul 2>&1
if errorlevel 1 (
    echo [ERROR] pyinstaller not found. Install it with: pip install pyinstaller
    popd
    pause
    exit /b 1
)

echo [2/4] Building Reverse1999_pet with PyInstaller into %DISTPATH% ...
pyinstaller --noconfirm --clean --onedir --windowed --name "Reverse1999_pet" --distpath "%DISTPATH%" ^
 -i icon.ico ^
 --add-data "index.html;." ^
 --add-data "skill_ui.html;." ^
 --add-data "spine-player.js;." ^
 --add-data "icons;icons" ^
 --hidden-import="PySide6.QtMultimedia" ^
 --hidden-import="pygame" ^
 --hidden-import="persona" ^
 --hidden-import="spider" ^
 --hidden-import="i18n" ^
 --hidden-import="tone" ^
 --hidden-import="crosstalk" ^
 --hidden-import="app_paths" ^
 --hidden-import="secretbox" ^
 --hidden-import="version" ^
 --hidden-import="uninstall_cleanup" ^
 panel.py

if errorlevel 1 (
    echo [ERROR] PyInstaller failed. Check the log above.
    popd
    pause
    exit /b 1
)

set APPDIR=%DISTPATH%\Reverse1999_pet
for %%F in (index.html skill_ui.html spine-player.js) do (
    if exist "%APPDIR%\_internal\%%F" copy /Y "%APPDIR%\_internal\%%F" "%APPDIR%\%%F" >nul
)
if exist "%APPDIR%\_internal\icons" xcopy /E /I /Y "%APPDIR%\_internal\icons" "%APPDIR%\icons" >nul
if exist characters xcopy /E /I /Y characters "%APPDIR%\characters" >nul

REM Software WebGL fallback for fresh VMs without GPU drivers.
if exist "vendor\swiftshader" (
    for %%F in (vk_swiftshader.dll vk_swiftshader_icd.json vulkan-1.dll d3dcompiler_47.dll) do (
        if exist "vendor\swiftshader\%%F" copy /Y "vendor\swiftshader\%%F" "%APPDIR%\_internal\PySide6\%%F" >nul
    )
    echo [INFO] SwiftShader fallback copied to _internal\PySide6.
)

echo.
echo [3/4] Build finished: %DISTPATH%\Reverse1999_pet\Reverse1999_pet.exe
echo [4/4] First run opens the setup guide (--oobe).
echo       Packaging with Setup Factory 9.5.3: see DISTRIBUTION.md
echo.
popd
pause
exit /b 0
