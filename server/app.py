"""
app.py - HTTP API and static host for the AgriAgent dashboard.

    GET  /api/punjab/meta     districts, crops, year range, data sources
    GET  /api/punjab/overview statistics for Punjab or one district (?district=<LGD>&crop=<name>)
    GET  /api/punjab/recommendations   PAU varieties and minimum support prices
    POST /api/upload          save and describe a visitor's file of any format
    GET  /api/upload/{id}     the saved summary of an earlier upload
    DELETE /api/upload/{id}   delete an upload from disk
    GET  /api/overview        evaluation: metrics, score, agents, adapter comparison, automation log, checks
    GET  /api/health          engine + index + OCR readiness
    POST /api/query           Server-Sent Events: route -> sources -> token... -> done
    GET  /api/ocr/samples     Punjabi PDFs available in data/
    GET  /api/ocr/preview     JPEG render of one sample page
    POST /api/ocr             Server-Sent Events: page... -> result  (sample or uploaded file)

Run with `python dashboard.py` from the repository root.
"""

import asyncio
import json
import os
import re
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agents import ocr_vocabulary_agent as ocr_agent
from server import llm, pipeline_bridge, punjab, retrieval, stats, uploads

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DIST = ROOT / "web" / "dist"
SAMPLE_RE = re.compile(r"^\d{1,2}_p\.pdf$")
MAX_UPLOAD_BYTES = 40 * 1024 * 1024
MAX_OCR_PAGES = 12
MAX_PAGE_TEXT = 6000
MAX_VOCAB_ROWS = 500
ALLOWED_UPLOADS = {".pdf"} | ocr_agent.IMAGE_EXTENSIONS
TOKEN_DELAY_SEC = float(os.environ.get("AGRI_STREAM_DELAY", "0.012"))

@asynccontextmanager
async def lifespan(_: FastAPI):
    if os.environ.get("AGRI_LLM_WARMUP", "0") == "1":
        llm.warm_up()  # load the local model at start-up instead of on the first question
    threading.Thread(target=retrieval.INDEX.build, daemon=True).start()  # warm the index without blocking startup
    yield


app = FastAPI(title="AgriAgent Punjab dashboard", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
app.add_middleware(  # the Vite dev server runs on another port
    CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST", "DELETE"], allow_headers=["*"],
)


def sse(event: str, payload: Dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
KEEPALIVE_SECONDS = float(os.environ.get("AGRI_SSE_KEEPALIVE", "15"))


# ---------------------------------------------------------------------------
# Public deployment: security headers and a small per-client rate limit on the costly routes
# ---------------------------------------------------------------------------
RATE_LIMITS = {"/api/query": (30, 60), "/api/upload": (10, 60), "/api/ocr": (10, 60)}  # path: (requests, seconds)
_hits: Dict[tuple, List[float]] = {}


@app.middleware("http")
async def harden(request: Request, call_next):
    limit = RATE_LIMITS.get(request.url.path) if request.method == "POST" else None
    if limit and os.environ.get("AGRI_RATE_LIMIT", "1") != "0":
        client = (request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "?"))
        now, key = time.time(), (client, request.url.path)
        recent = [t for t in _hits.get(key, []) if now - t < limit[1]]
        if len(recent) >= limit[0]:
            return JSONResponse({"detail": "Too many requests. Wait a minute and try again."}, status_code=429,
                                headers={"Retry-After": str(limit[1])})
        _hits[key] = recent + [now]
        if len(_hits) > 5000:
            _hits.clear()
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    # Hosts such as ModelScope Studios show the app inside a frame on their own page. List those sites in
    # AGRI_FRAME_ANCESTORS (space-separated); by default no site may frame the app.
    frame_ancestors = os.environ.get("AGRI_FRAME_ANCESTORS", "").strip()
    if not frame_ancestors:
        response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Content-Security-Policy",
                                "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                                f"font-src 'self' data:; frame-ancestors {frame_ancestors or chr(39) + 'none' + chr(39)}")
    return response


# ---------------------------------------------------------------------------
# Punjab statistics (public pages)
# ---------------------------------------------------------------------------
@app.get("/api/punjab/meta")
def punjab_meta() -> Dict[str, Any]:
    return punjab.meta()


@app.get("/api/punjab/overview")
def punjab_overview(district: Optional[int] = None, crop: str = "Wheat") -> Dict[str, Any]:
    known = {d["lgd"] for d in punjab.meta()["districts"]}
    if district is not None and district not in known:
        raise HTTPException(status_code=404, detail="Unknown district.")
    return punjab.overview(district, crop)


@app.get("/api/punjab/recommendations")
def punjab_recommendations() -> Dict[str, Any]:
    return punjab.recommendations()


# ---------------------------------------------------------------------------
# Visitor uploads (any format)
# ---------------------------------------------------------------------------
@app.post("/api/upload")
async def upload(file: Optional[UploadFile] = File(default=None), sample: Optional[str] = Form(default=None),
                 pages: Optional[str] = Form(default=None)) -> Dict[str, Any]:
    if pages and not re.fullmatch(r"[\d,\-\s]{1,40}", pages):
        raise HTTPException(status_code=400, detail="Pages must look like 1-3,7.")
    if file is not None:
        body = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(body) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="File is larger than 40 MB.")
        if not body:
            raise HTTPException(status_code=400, detail="The file is empty.")
        name, keep = Path(file.filename or "upload").name[:120], True
    elif sample:
        path = _sample_path(sample)
        body, name, keep = path.read_bytes(), path.name, False  # already in data/; only the summary is saved
    else:
        raise HTTPException(status_code=400, detail="Choose a file to upload.")
    return await asyncio.to_thread(uploads.analyse, name, body, pages, MAX_OCR_PAGES, keep)


@app.get("/api/upload/{upload_id}")
def upload_get(upload_id: str) -> Dict[str, Any]:
    result = uploads.load(upload_id)
    if result is None:
        raise HTTPException(status_code=404, detail="That upload is no longer stored.")
    return result


@app.delete("/api/upload/{upload_id}")
def upload_delete(upload_id: str) -> Dict[str, Any]:
    if not uploads.remove(upload_id):
        raise HTTPException(status_code=404, detail="That upload is no longer stored.")
    return {"deleted": upload_id}


# ---------------------------------------------------------------------------
# Evaluation overview
# ---------------------------------------------------------------------------
@app.get("/api/overview")
def overview() -> Dict[str, Any]:
    return stats.build_overview()


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"engine": pipeline_bridge.engine_name(), "index": retrieval.INDEX.stats(), "ocr": ocr_agent.ocr_status(),
            "llm": llm.status()}


# ---------------------------------------------------------------------------
# Query (streamed)
# ---------------------------------------------------------------------------
class QueryRequest(BaseModel):
    query: str = Field(min_length=2, max_length=600)
    district: Optional[str] = Field(default=None, max_length=60)
    upload_ids: List[str] = Field(default_factory=list, max_length=10)
    generate: bool = True  # also stream a model-written answer from the retrieved sources


async def _llm_events(query: str, result: Dict[str, Any]) -> AsyncIterator[str]:
    """Generation step of RAG: stream a model-written answer grounded in the retrieved sources."""
    context = result.get("context") or []
    if not context:
        return
    name = llm.model_name()
    yield sse("llm_start", {"model": name, "backend": llm.backend(), "loading": not llm.is_loaded(), "sources": len(context),
                            **llm.device()})
    if llm.is_loading():  # the start-up download/load can take many minutes on a CPU host: do not hold the visitor
        yield sse("llm_error", {"message": f"{name} is still being downloaded and loaded after a restart, so it cannot "
                                           "write an answer yet. The quoted answer above is complete; ask again in a "
                                           "few minutes."})
        return
    started = time.perf_counter()
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    stop = threading.Event()

    def work() -> None:
        try:
            for piece in llm.stream(query, context, result.get("computed", ""), stop):
                loop.call_soon_threadsafe(queue.put_nowait, ("token", piece))
            loop.call_soon_threadsafe(queue.put_nowait, ("end", None))
        except Exception as error:  # noqa: BLE001 - shown to the visitor, the quoted answer stays
            loop.call_soon_threadsafe(queue.put_nowait, ("error", f"{type(error).__name__}: {error}"))

    loop.run_in_executor(None, work)
    chars = 0
    try:
        while True:
            try:
                kind, value = await asyncio.wait_for(queue.get(), timeout=KEEPALIVE_SECONDS)
            except asyncio.TimeoutError:
                # A slow CPU model can be silent for minutes before its first word; proxies (e.g. ModelScope's
                # gateway) close idle connections. An SSE comment keeps the connection open and is ignored by the page.
                yield ": keep-alive\n\n"
                continue
            if kind == "token":
                chars += len(value)
                yield sse("llm_token", {"text": value})
            elif kind == "error":
                yield sse("llm_error", {"message": f"The model could not answer ({value}). The quoted answer above is unaffected."})
                return
            else:
                break
    finally:
        stop.set()  # visitor left or pressed Stop: end generation early
    seconds = round(time.perf_counter() - started, 2)
    yield sse("trace", {"step": "generate", "detail": f"{name} wrote an answer from {len(context)} retrieved source"
                                                       f"{'s' if len(context) != 1 else ''} in {seconds}s"})
    yield sse("llm_done", {"model": name, "seconds": seconds, "chars": chars})


async def _lite_events(query: str, district: Optional[str], upload_ids: List[str], generate: bool = True) -> AsyncIterator[str]:
    started = time.perf_counter()
    extra = uploads.passages_for(upload_ids)
    result = await asyncio.to_thread(retrieval.answer, query, 5, district, extra)
    route = result["route"]
    scope = f", focused on {district}" if district else ""
    yield sse("trace", {"step": "route", "detail": f"Looked in {route['label']}{scope}", **route})
    if route.get("intent") == "structured":
        yield sse("trace", {"step": "retrieve",
                            "detail": f"Queried extracted_records in {result['retrieval_sec']}s; {len(result['sources'])} cited record{'s' if len(result['sources']) != 1 else ''}"})
    else:
        yield sse("trace", {"step": "retrieve",
                            "detail": f"Searched {result['passages_searched']:,} passages in {result['retrieval_sec']}s; kept {len(result['sources'])}"})
    yield sse("sources", {"sources": result["sources"]})
    # The extractive answer is ready at once; it is sent in word-sized chunks over the same
    # stream contract the pipeline engine uses.
    for chunk in re.findall(r"\S+\s*", result["answer"]):
        yield sse("token", {"text": chunk})
        if TOKEN_DELAY_SEC:
            await asyncio.sleep(TOKEN_DELAY_SEC)
    if generate and llm.enabled():
        async for event in _llm_events(query, result):
            yield event
    yield sse("done", {"engine": "lite", "elapsed_sec": round(time.perf_counter() - started, 2),
                       "sources": len(result["sources"]), "llm": llm.model_name() if generate and llm.enabled() else None})


async def _pipeline_events(query: str) -> AsyncIterator[str]:
    started = time.perf_counter()
    yield sse("trace", {"step": "route", "detail": "Handing the question to run.py (full multi-agent pipeline)"})
    async for event, payload in pipeline_bridge.stream_pipeline(query):
        yield sse(event, payload)
    yield sse("done", {"engine": "pipeline", "elapsed_sec": round(time.perf_counter() - started, 2), "sources": 0})


@app.post("/api/query")
async def query(request: QueryRequest) -> StreamingResponse:
    text = request.query.strip()
    events = (_pipeline_events(text) if pipeline_bridge.engine_name() == "pipeline"
              else _lite_events(text, request.district, request.upload_ids, request.generate))

    async def guarded() -> AsyncIterator[str]:
        try:
            async for chunk in events:
                yield chunk
        except Exception as error:
            yield sse("error", {"message": f"The query failed: {error}"})

    return StreamingResponse(guarded(), media_type="text/event-stream", headers=SSE_HEADERS)


# ---------------------------------------------------------------------------
# OCR vocabulary agent
# ---------------------------------------------------------------------------
def _sample_path(name: str) -> Path:
    if not SAMPLE_RE.match(name or ""):
        raise HTTPException(status_code=400, detail="Unknown sample file.")
    path = DATA / name
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"{name} is not in data/.")
    return path


@app.get("/api/ocr/samples")
def ocr_samples() -> Dict[str, Any]:
    import pymupdf

    samples = []
    for path in sorted(DATA.glob("*_p.pdf"), key=lambda p: int(p.stem.split("_")[0])):
        with pymupdf.open(str(path)) as doc:
            samples.append({"name": path.name, "pages": len(doc), "size_mb": round(path.stat().st_size / 1e6, 1)})
    return {"samples": samples, "ocr": ocr_agent.ocr_status(), "max_pages": MAX_OCR_PAGES}


@app.get("/api/ocr/preview")
def ocr_preview(sample: str, page: int = 1) -> Response:
    import pymupdf

    with pymupdf.open(str(_sample_path(sample))) as doc:
        if not 1 <= page <= len(doc):
            raise HTTPException(status_code=400, detail="Page out of range.")
        image = doc[page - 1].get_pixmap(dpi=90).tobytes("jpeg", jpg_quality=72)
    return Response(content=image, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


def _trim_result(result: Dict[str, Any]) -> Dict[str, Any]:
    pages = [{**p, "text": p["text"][:MAX_PAGE_TEXT], "truncated": len(p["text"]) > MAX_PAGE_TEXT}
             for p in result["pages"]]
    return {**result, "pages": pages, "vocabulary": result["vocabulary"][:MAX_VOCAB_ROWS],
            "vocabulary_total": len(result["vocabulary"])}


async def _ocr_events(path: Path, pages: Optional[str], cleanup: Optional[Path]) -> AsyncIterator[str]:
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()

    def work() -> None:
        try:
            result = ocr_agent.process_document(
                str(path), pages=pages, max_pages=MAX_OCR_PAGES,
                on_progress=lambda event: loop.call_soon_threadsafe(queue.put_nowait, ("page", event)),
            )
            loop.call_soon_threadsafe(queue.put_nowait, ("result", _trim_result(result)))
        except (ocr_agent.OCRUnavailable, ValueError, FileNotFoundError) as error:
            loop.call_soon_threadsafe(queue.put_nowait, ("error", {"message": str(error)}))
        except Exception as error:
            loop.call_soon_threadsafe(queue.put_nowait, ("error", {"message": f"Could not read this file: {error}"}))

    threading.Thread(target=work, daemon=True).start()
    try:
        while True:
            event, payload = await queue.get()
            yield sse(event, payload)
            if event in ("result", "error"):
                break
    finally:
        if cleanup:
            cleanup.unlink(missing_ok=True)


@app.post("/api/ocr")
async def run_ocr(
    sample: Optional[str] = Form(default=None),
    pages: Optional[str] = Form(default=None),
    file: Optional[UploadFile] = File(default=None),
) -> StreamingResponse:
    if pages and not re.fullmatch(r"[\d,\-\s]{1,40}", pages):
        raise HTTPException(status_code=400, detail="Pages must look like 1-3,7.")
    cleanup: Optional[Path] = None
    if file is not None:
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in ALLOWED_UPLOADS:
            raise HTTPException(status_code=400, detail="Upload a PDF or an image (PNG, JPG, TIFF, WebP).")
        body = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(body) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="File is larger than 40 MB.")
        handle = tempfile.NamedTemporaryFile(delete=False, suffix=suffix, prefix="agri_upload_")
        handle.write(body)
        handle.close()
        path = cleanup = Path(handle.name)
    elif sample:
        path = _sample_path(sample)
    else:
        raise HTTPException(status_code=400, detail="Choose a sample or upload a file.")
    return StreamingResponse(_ocr_events(path, pages, cleanup), media_type="text/event-stream", headers=SSE_HEADERS)


# ---------------------------------------------------------------------------
# Static web app (after `npm run build` in web/)
# ---------------------------------------------------------------------------
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str) -> Response:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found.")
        candidate = (DIST / full_path).resolve()
        if full_path and candidate.is_file() and DIST.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(DIST / "index.html")
else:
    @app.get("/", include_in_schema=False)
    def not_built() -> JSONResponse:
        return JSONResponse({"message": "API is running. Build the web app with: cd web && npm install && npm run build"})
