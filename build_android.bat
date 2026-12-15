@echo off
setlocal
cd /d "%~dp0android_app"

echo === CholoPori Android APK Builder ===
where flutter >nul 2>nul
if %ERRORLEVEL% neq 0 (
    echo Error: Flutter SDK is not installed on PATH.
    pause
    exit /b 1
)

call flutter create --platforms=android --org com.cholopori --project-name cholopori .
if %ERRORLEVEL% neq 0 exit /b %ERRORLEVEL%

python tool\configure_android.py
if %ERRORLEVEL% neq 0 exit /b %ERRORLEVEL%

call flutter pub get
if %ERRORLEVEL% neq 0 exit /b %ERRORLEVEL%

call flutter analyze
if %ERRORLEVEL% neq 0 exit /b %ERRORLEVEL%

call flutter test
if %ERRORLEVEL% neq 0 exit /b %ERRORLEVEL%

call flutter build apk --release
if %ERRORLEVEL% neq 0 exit /b %ERRORLEVEL%

if not exist "..\dist" mkdir "..\dist"
copy /Y "build\app\outputs\flutter-apk\app-release.apk" "..\dist\CholoPori-Android.apk"
echo.
echo Build complete: dist\CholoPori-Android.apk
pause
