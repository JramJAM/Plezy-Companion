@echo off
rem SPDX-FileCopyrightText: 2026 JramJAM
rem SPDX-License-Identifier: GPL-3.0-or-later

setlocal DisableDelayedExpansion
for %%F in (editor editor_core playback module_settings auto_shaders shader_view capture_files organizer organizer_view appearance windows_appearance config_view desktop live presets settings_validation show_library shows subtitles switcher theme_dialogs theme_library theme_picker viewport windows workbench) do (
    if not exist "%~dp0src\%%F.py" (
        echo A required file is missing. Restore the checkout and keep src beside this launcher.
        pause
        exit /b 1
    )
)
set "probe=import sys, tkinter; root=tkinter.Tk(); root.withdraw(); root.destroy(); sys.exit(sys.version_info[:2] < (3, 10))"
where uv.exe >nul 2>&1
if not errorlevel 1 (
    for /f "delims=" %%P in ('uv python find --offline --no-project ">=3.10" 2^>nul') do if exist "%%~dpPpythonw.exe" (
        "%%P" -I -B -c "%probe%" >nul 2>&1
        if not errorlevel 1 (
            start "" "%%~dpPpythonw.exe" -E -s -B "%~dp0src\editor.py" %*
            exit /b 0
        )
    )
)
where pyw.exe >nul 2>&1
if not errorlevel 1 (
    py.exe -3 -I -B -c "%probe%" >nul 2>&1
    if not errorlevel 1 (
        start "" pyw.exe -3 -E -s -B "%~dp0src\editor.py" %*
        exit /b 0
    )
)
for /f "delims=" %%P in ('where pythonw.exe 2^>nul') do if exist "%%~dpPpython.exe" (
    "%%~dpPpython.exe" -I -B -c "%probe%" >nul 2>&1
    if not errorlevel 1 (
        start "" "%%P" -E -s -B "%~dp0src\editor.py" %*
        exit /b 0
    )
)
echo Install Python 3.10 or newer with Tcl/Tk. See the installation steps in README.md.
pause
exit /b 1
