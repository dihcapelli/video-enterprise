#!/usr/bin/env python3
"""Sobe o Studio 16-bit localmente: python run.py  →  http://localhost:8000"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "backend"))

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        reload=os.getenv("RELOAD", "0") == "1",
        app_dir=str(Path(__file__).parent / "backend"),
    )
