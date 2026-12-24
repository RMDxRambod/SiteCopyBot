@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title SiteCopyBot installer

echo SiteCopyBot installer
echo ------------------------

rem --- find Python >= 3.10 (py launcher first, then python) ---
set "PY="
py -3 -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
    python -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)" >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
if not defined PY (
    echo [X] Python 3.10+ not found.
    echo     Install it from https://www.python.org/downloads/
    echo     IMPORTANT: tick "Add python.exe to PATH" on the first install screen.
    echo     Then double-click install.bat again.
    pause
    exit /b 1
)
for /f "delims=" %%v in ('%PY% --version 2^>^&1') do echo [OK] %%v

rem --- existing .env ---
if exist .env (
    set /p OVERWRITE="A .env file already exists. Overwrite it? [y/N] "
    if /i not "%OVERWRITE%"=="y" (
        echo Keeping existing .env.
        set /p STARTNOW="Start the bot now? [y/N] "
        if /i "%STARTNOW%"=="y" (
            echo Starting... you should see: [bot] @your_bot online
            echo Stop it any time with Ctrl+C. This window must stay open.
            %PY% bot.py
        ) else (
            echo Later, run:  %PY% bot.py
        )
        pause
        exit /b 0
    )
)

echo.
echo 1^) Bot token: create a bot with @BotFather in Telegram ^(/newbot^),
echo    it gives you a token like 123456789:AAE...  Never share it.
set /p TOKEN="   Paste your bot token: "
set "TOKEN=%TOKEN: =%"

rem light validation: digits, colon, rest
echo %TOKEN% | findstr /r "^[0-9][0-9]*:." >nul
if errorlevel 1 (
    echo [X] That token does not look right ^(it should look like 123456789:AAE...^).
    pause
    exit /b 1
)

echo.
echo 2^) Your numeric Telegram ID: send /start to @userinfobot, it replies with a number.
set /p ADMIN_ID="   Your numeric ID: "
set "ADMIN_ID=%ADMIN_ID: =%"

echo %ADMIN_ID% | findstr /r "^[0-9][0-9,]*$" >nul
if errorlevel 1 (
    echo [X] ID must be digits only ^(comma-separate several admins, e.g. 111111,222222^).
    pause
    exit /b 1
)

rem --- write .env ---
> .env echo # SiteCopyBot config - keep this file private, never share the token.
>>.env echo BOT_TOKEN=%TOKEN%
>>.env echo ADMIN_USER_IDS=%ADMIN_ID%
>>.env echo.
>>.env echo # Safe defaults ^(edit if you know what you are doing^)
>>.env echo PREVIEW_TTL_HOURS=2
>>.env echo DOWNLOAD_TTL_HOURS=24
>>.env echo DEFAULT_MAX_PAGES=1000
>>.env echo MAX_FILES=15000
>>.env echo MAX_TOTAL_MB=2048
>>.env echo MAX_FILE_MB=100
>>.env echo DOWNLOAD_WORKERS=8
>>.env echo DISK_RESERVE_MB=500

echo.
echo [OK] .env written. Only you ^(%ADMIN_ID%^) can use this bot.
echo [!] In Iran: keep your VPN ON while the bot runs, or it cannot reach Telegram.

set /p STARTNOW="Start the bot now? [y/N] "
if /i "%STARTNOW%"=="y" (
    echo Starting... you should see: [bot] @your_bot online
    echo Stop it any time with Ctrl+C. This window must stay open.
    %PY% bot.py
) else (
    echo Later, run:  %PY% bot.py
)
pause
endlocal
