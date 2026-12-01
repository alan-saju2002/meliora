#!/usr/bin/env python3
"""
MELIORA – CSM Inter-Eparchial Arts Fest
Application Entry Point & Dev Server
"""
import sys
import asyncio
import logging
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# Add current directory to Python module search path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.config import (
    APP_HOST, APP_PORT, DB_PATH, UPLOADS_DIR, IS_PERSISTENT_STORAGE,
    FESTIVAL_NAME, FESTIVAL_SUBTITLE
)
from backend.seed import seed_database
from backend.app import create_app
from aiohttp import web

def run():
    print(f"==================================================")
    print(f"  {FESTIVAL_NAME} – {FESTIVAL_SUBTITLE}")
    print(f"==================================================")
    storage_mode = "PERSISTENT VOLUME" if IS_PERSISTENT_STORAGE else "LOCAL/EPHEMERAL"
    print(f"Database [{storage_mode}]: {DB_PATH}")
    print(f"Uploads: {UPLOADS_DIR}")
    
    # Initialize and seed database if necessary
    print("Checking database initialization...")
    seed_database()
    
    # Start web server
    app = create_app()
    print(f"\nServer online and listening on:")
    print(f"-> Landing & Portals: http://{APP_HOST}:{APP_PORT}/")
    print(f"-> Student Portal:    http://{APP_HOST}:{APP_PORT}/student")
    print(f"-> Admin Portal:      http://{APP_HOST}:{APP_PORT}/admin")
    print(f"-> Master Portal:     http://{APP_HOST}:{APP_PORT}/master")
    print(f"\nDefault Master Account: csm2027 / @Csm2027")
    print(f"Default Admin Account:  admin1 / Admin@Meliora2026")
    print(f"Default Student Login:  A101 (No password required)\n")
    
    web.run_app(app, host=APP_HOST, port=APP_PORT)

if __name__ == "__main__":
    run()
