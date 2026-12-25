@echo off
setlocal
title Task Orchestrator - install for this user
if not exist "%~dp0task-orchestrator\SKILL.md" (
  echo Please extract the entire ZIP into one folder before starting.
  pause
  exit /b 1
)
py -3.13 -I -B -c "import sys" >nul 2>&1
if not errorlevel 1 (
  py -3.13 -I -B "%~dp0install.py" %*
  goto done
)
py -3 -I -B -c "import sys;sys.exit(sys.version_info < (3,11))" >nul 2>&1
if not errorlevel 1 (
  py -3 -I -B "%~dp0install.py" %*
  goto done
)
python -I -B -c "import sys;sys.exit(sys.version_info < (3,11))" >nul 2>&1
if not errorlevel 1 (
  python -I -B "%~dp0install.py" %*
  goto done
)
echo Python 3.11+ is required. Install Python 3.13 or follow the manual steps in INSTALL.md.
pause
exit /b 1
:done
set "rc=%ERRORLEVEL%"
if not "%rc%"=="0" echo See INSTALL.md for the offline option and updates.
if not defined TASK_ORCHESTRATOR_NO_PAUSE pause
exit /b %rc%