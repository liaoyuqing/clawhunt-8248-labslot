#!/usr/bin/env python3
"""Container entry point: migrate, seed idempotently, then serve the API/SPA."""
import os
import subprocess
import sys

import uvicorn

subprocess.check_call([sys.executable, "-m", "app.bootstrap", "--seed"])
uvicorn.run(
    "app.main:app",
    host=os.environ.get("LABSLOT_HOST", ""),
    port=int(os.environ.get("PORT", "8000")),
    log_level=os.environ.get("LABSLOT_LOG_LEVEL", "info"),
)
