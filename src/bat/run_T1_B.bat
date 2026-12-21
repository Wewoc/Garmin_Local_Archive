@echo off
:: run_T1_B.bat - Garmin Local Archive - T1 launcher for VARIANT B (the official Personal API), in a TEST COPY.
::
:: What it does (nothing here touches the working folder or your real archive):
::   1. copies this src tree to <T1B>\src (marker file .gla_t1b; --mirror only into a folder that carries it)
::   2. selects variant B IN THE COPY (compiler\select_variant.py B), the working folder stays variant A
::   3. builds its own venv from requirements-personal.txt (no garminconnect) and checks that garminconnect is absent
::   4. starts garmin_app.py from the copy with a TEST HOME: USERPROFILE, HOME, APPDATA, LOCALAPPDATA point to <T1B>\home,
::      so the settings file, the default archive (home\local_archive), the GUI lock file and crash reports stay in the copy
::
:: Where: %GLA_T1B_DIR%, default D:\Garmin\T1_B.   GLA_T1B_NOSTART=1 stops before the start (used for checks).
:: Limit: the Windows Credential Manager belongs to the Windows user and is NOT redirected. "Save key" in this copy writes
::        the entry personal_api_enc_key there, "Remove key" deletes it.
:: Needs the same `python` on PATH as run_T1.bat (3.13). No check_deps.py: it looks at garminconnect and GitHub.

setlocal EnableExtensions DisableDelayedExpansion

set "SRC=%~dp0.."
for %%I in ("%SRC%") do set "SRC=%%~fI"
for %%I in ("%SRC%\..") do set "ROOT=%%~fI"
if defined GLA_T1B_DIR (set "DEST=%GLA_T1B_DIR%") else (set "DEST=D:\Garmin\T1_B")
for %%I in ("%DEST%") do set "DEST=%%~fI"

where python >nul 2>nul || goto :no_python

:: Guard: the target must not be the source, inside it, above it, a drive root or any folder named garmin_data (the real
:: archive); an existing target must be empty or carry the marker. Exit 2 = refused target, 3 = foreign non-empty folder.
:: The paths go in through the environment, not as arguments: a trailing backslash (C:\) would eat the closing quote.
set "GLA_T1B_CHK_SRC=%SRC%"
set "GLA_T1B_CHK_DEST=%DEST%"
python -I -c "import os,sys;s,d=[os.path.normcase(os.path.realpath(os.environ[k])) for k in ('GLA_T1B_CHK_SRC','GLA_T1B_CHK_DEST')];bad=d==s or s.startswith(d+os.sep) or d.startswith(s+os.sep) or os.path.dirname(d)==d or 'garmin_data' in [x.lower() for x in d.split(os.sep)];bad and sys.exit(2);m=os.path.exists(os.path.join(d,'.gla_t1b'));n=os.path.isdir(d) and bool(os.listdir(d));sys.exit(3 if n and not m else 0)"
if errorlevel 3 goto :bad_notempty
if errorlevel 2 goto :bad_dest
if errorlevel 1 goto :fail_guard

if not exist "%DEST%" mkdir "%DEST%"
if not exist "%DEST%" goto :fail_mkdir
> "%DEST%\.gla_t1b" echo GLA T1 test copy of variant B. Made by run_T1_B.bat. Safe to delete.

echo.
echo === Variant B test copy ===
echo Source : %SRC%
echo Copy   : %DEST%\src
robocopy "%SRC%" "%DEST%\src" /MIR /XD __pycache__ .hypothesis tests screenshots coverage_out /XF *.log /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto :fail_copy
copy /Y "%ROOT%\requirements-personal.txt" "%DEST%\requirements-personal.txt" >nul || goto :fail_req

pushd "%DEST%\src" || goto :fail_copy
python compiler\select_variant.py B || goto :fail_variant
python compiler\select_variant.py --check | findstr /b /c:"B requirements-personal.txt" >nul || goto :fail_variant

set "VPY=%DEST%\venv\Scripts\python.exe"
if not exist "%VPY%" python -m venv "%DEST%\venv" || goto :fail_venv
"%VPY%" -m pip install -q -r "%DEST%\requirements-personal.txt" || goto :fail_pip
"%VPY%" -I -c "import importlib.util,sys;sys.exit(1 if importlib.util.find_spec('garminconnect') else 0)" || goto :fail_garminconnect

set "TH=%DEST%\home"
if not exist "%TH%\AppData\Roaming" mkdir "%TH%\AppData\Roaming"
if not exist "%TH%\AppData\Local" mkdir "%TH%\AppData\Local"
set "USERPROFILE=%TH%"
set "HOME=%TH%"
set "APPDATA=%TH%\AppData\Roaming"
set "LOCALAPPDATA=%TH%\AppData\Local"
set "PYTHONUTF8=1"

echo Variant: B (checked in the copy), garminconnect is not installed
echo Test home: %TH%
echo Default archive of the copy: %TH%\local_archive
echo Your real archive and your real settings file are not touched.
echo Note: the Windows Credential Manager is shared with your Windows user (entry personal_api_enc_key).
echo.
if "%GLA_T1B_NOSTART%"=="1" goto :nostart

"%VPY%" garmin_app.py
if errorlevel 1 echo.
if errorlevel 1 echo === App exited with an error ^(errorlevel %errorlevel%^) ===
popd
pause
exit /b 0

:nostart
echo GLA_T1B_NOSTART=1: stopped before the start.
popd
exit /b 0

:no_python
echo python was not found on PATH.
goto :fail_end
:bad_dest
echo Refused: the target %DEST% is the source, inside it, above it, a drive root or a garmin_data folder.
goto :fail_end
:bad_notempty
echo Refused: %DEST% is not empty and has no .gla_t1b marker, so it is not a copy made by this script.
goto :fail_end
:fail_guard
echo The target check could not run.
goto :fail_end
:fail_mkdir
echo Could not create %DEST%.
goto :fail_end
:fail_copy
echo Copying the source tree failed.
goto :fail_end
:fail_req
echo requirements-personal.txt was not found next to the source tree.
goto :fail_end
:fail_variant
echo Selecting variant B in the copy failed.
goto :fail_end
:fail_venv
echo Creating the venv failed.
goto :fail_end
:fail_pip
echo Installing requirements-personal.txt failed.
goto :fail_end
:fail_garminconnect
echo garminconnect is installed in the venv, so this is not variant B. Stopped.
goto :fail_end
:fail_end
echo.
echo run_T1_B.bat stopped.
if not "%GLA_T1B_NOSTART%"=="1" pause
exit /b 1
