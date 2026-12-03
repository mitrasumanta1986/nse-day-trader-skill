@echo off
REM Windows Task Scheduler entry point - runs the live feed on demand.
REM
REM Set GH_DISPATCH_TOKEN first (fine-grained PAT, Actions: Read and write):
REM   setx GH_DISPATCH_TOKEN "github_pat_..."
REM then schedule this file every 5 minutes, 09:00-16:30 on weekdays.
REM
REM Task Scheduler has no 5-minute "repeat while I am logged off" option on
REM every edition, so use the .bat from a scheduler that retries on failure.

if "%GH_DISPATCH_TOKEN%"=="" (
  echo GH_DISPATCH_TOKEN is not set.
  exit /b 1
)

bash "%~dp0dispatch_workflow.sh" live.yml master
