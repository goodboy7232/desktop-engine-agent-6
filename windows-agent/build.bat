@echo off
:: ============================================================
:: Windows Control Agent — Build Script
:: ============================================================
:: Yeh script .exe file build karta hai.
:: Run karo: build.bat
:: Output:   dist\WindowsControlAgent.exe
:: ============================================================

echo.
echo  ====================================================
echo   Windows Control Agent - Build Process
echo  ====================================================
echo.

:: Python check karo
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python nahi mila! Python 3.9+ install karo.
    pause
    exit /b 1
)

echo [1/4] Python found.

:: Dependencies install karo
echo [2/4] Dependencies install ho rahi hain...
pip install -r requirements.txt -q
if %errorlevel% neq 0 (
    echo [ERROR] Dependencies install fail ho gayi!
    pause
    exit /b 1
)
echo       Done!

:: Previous build clean karo
echo [3/4] Previous build clean ho raha hai...
if exist dist rmdir /s /q dist
if exist build rmdir /s /q build
echo       Done!

:: PyInstaller se build karo
echo [4/4] .exe build ho raha hai (thoda time lagega)...
pyinstaller build.spec --noconfirm
if %errorlevel% neq 0 (
    echo [ERROR] Build fail ho gayi!
    pause
    exit /b 1
)

echo.
echo  ====================================================
echo   Build Successful!
echo  ====================================================
echo.
echo   Output: dist\WindowsControlAgent.exe
echo.
echo   IMPORTANT: Admin mode mein run karo:
echo   - .exe par Right Click → "Run as Administrator"
echo   - Ya build.spec mein uac_admin=True already set hai
echo     to UAC prompt automatically aayega.
echo.
pause
