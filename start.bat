@echo off
echo Starting Silverfish System...
echo ============================
echo 1. Checking Environment...

if not exist ".env" (
    echo [ERROR] .env file not found! Please create it based on .env.example
    pause
    exit /b
)

echo 2. Launching Services...
echo Frontend will open in browser automatically at http://localhost:3000
echo ============================

npm run dev
