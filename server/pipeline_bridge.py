"""
pipeline_bridge.py - optional bridge from the dashboard to the full multi-agent pipeline.

Set AGRI_QUERY_ENGINE=pipeline to answer dashboard questions with `python run.py --query ...`
(needs torch, the SmolLM3 adapter and the built db/ stores). stdout is streamed line by line as
trace events; the block printed after "Summary" is streamed as the answer.
"""

import asyncio
import os
import shlex
import sys
from pathlib import Path
from typing import Any, AsyncIterator, Dict, Tuple

ROOT = Path(__file__).resolve().parents[1]
RULE = "-" * 20


def engine_name() -> str:
    return "pipeline" if os.environ.get("AGRI_QUERY_ENGINE", "lite").lower() == "pipeline" else "lite"


def _command(query: str) -> list:
    override = os.environ.get("AGRI_PIPELINE_CMD")
    base = shlex.split(override) if override else [sys.executable, "run.py"]
    return base + ["--query", query]


async def stream_pipeline(query: str) -> AsyncIterator[Tuple[str, Dict[str, Any]]]:
    """Yield (event, payload) pairs: 'trace' lines while stages run, then 'token' chunks."""
    proc = await asyncio.create_subprocess_exec(
        *_command(query), cwd=str(ROOT), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
    )
    in_summary = False
    try:
        assert proc.stdout is not None
        async for raw in proc.stdout:
            line = raw.decode("utf-8", errors="replace").rstrip()
            if in_summary:
                if line.strip().startswith(RULE):
                    in_summary = False
                    continue
                yield "token", {"text": line.strip() + "\n"}
            elif "Summary" in line and line.strip().endswith(":"):
                in_summary = True
            elif line.strip().startswith("[STAGE") or line.strip().startswith("*"):
                yield "trace", {"step": "pipeline", "detail": line.strip()}
        code = await proc.wait()
        if code != 0:
            yield "error", {"message": f"run.py exited with code {code}. Check that db/ is built and model dependencies are installed."}
    finally:
        if proc.returncode is None:
            proc.kill()
