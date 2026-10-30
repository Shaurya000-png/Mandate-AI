@echo off
setlocal

REM Navigate to project root directory
cd /d "%~dp0.."

echo ===================================================
echo  Opening MandateMCP Recording and Demo Environment
echo ===================================================

REM 1. Open live Audit Stream in a dedicated terminal window
start "MandateMCP - Live Audit Stream" cmd /k "python scripts/audit_stream.py"

REM 2. Open Buyer Agent in a dedicated terminal window
start "MandateMCP - Buyer Agent Demo" cmd /k "python -m agent.buyer_agent"

REM 3. Open Razorpay Test Mode Orders Dashboard in default browser
start https://dashboard.razorpay.com/app/orders

REM 4. Open project in VS Code
call code .

echo.
echo Demo environment windows launched successfully!
exit /b 0
