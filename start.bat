@echo off
echo ===================================================
echo Starting AI Job Intelligence System v3.0...
echo ===================================================

echo.
echo [1/3] Activating Virtual Environment...
call .\venv\Scripts\activate

echo.
echo [2/3] Checking API Key Status...
python debug_api.py

echo.
echo [3/3] Starting Server...
echo The dashboard will be available at: http://127.0.0.1:8000
echo.
uvicorn main:app --reload
