@echo off
REM Developer build: creates dist\CoolCore\CoolCore.exe and, if Inno Setup 6 is installed,
REM dist\installer\CoolCore_Setup.exe plus its SHA-256 checksum.
REM (End users never need this: they just run CoolCore_Setup.exe.)
setlocal
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist .venv (
  %PY% -m venv .venv || goto :error
)
call .venv\Scripts\activate.bat || goto :error
python -m pip install --upgrade pip || goto :error
python -m pip install -r requirements-dev.txt || goto :error
python -m pytest -q tests || goto :error
pyinstaller coolcore.spec --noconfirm --clean || goto :error
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist %ISCC% (
  %ISCC% installer\CoolCore.iss || goto :error
  certutil -hashfile dist\installer\CoolCore_Setup.exe SHA256
) else (
  echo Inno Setup 6 not found - skipped CoolCore_Setup.exe. Get it from https://jrsoftware.org/isdl.php
)
echo.
echo Build complete.
exit /b 0
:error
echo Build failed with error %errorlevel%.
exit /b %errorlevel%
