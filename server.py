"""
PDF/Image -> Markdown OCR web app, backed by a local GLM-OCR model on Ollama.

Run:
    python server.py
Then open http://localhost:8000

The server:
  - serves the single-page frontend (static/index.html)
  - accepts a PDF or image upload
  - rasterizes each PDF page to a PNG (PyMuPDF)
  - sends each page/image to Ollama's native /api/generate endpoint
  - streams the per-page Markdown back to the browser as NDJSON
"""
from __future__ import annotations

import base64
import io
import json
import os

import httpx
import pymupdf  # PyMuPDF
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

# ---- Configuration (overridable via environment variables) ------------------
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("OCR_MODEL", "glm-ocr:latest")
DEFAULT_PROMPT = os.environ.get("OCR_PROMPT", "Text Recognition:")
# GLM-OCR needs a large context for the image tokens; 4096 (Ollama default) is
# too small and produces empty/garbled output.
NUM_CTX = int(os.environ.get("OCR_NUM_CTX", "16384"))
# Per-page request timeout in seconds (CPU inference can be slow).
REQUEST_TIMEOUT = float(os.environ.get("OCR_TIMEOUT", "600"))

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(HERE, "static")

app = FastAPI(title="PDF/Image -> Markdown OCR")


def _ndjson(obj: dict) -> bytes:
    return (json.dumps(obj) + "\n").encode("utf-8")


def _render_pdf_pages(data: bytes, scale: float):
    """Yield (page_index, total_pages, png_bytes) for each page of a PDF."""
    doc = pymupdf.open(stream=data, filetype="pdf")
    total = doc.page_count
    matrix = pymupdf.Matrix(scale, scale)
    for i in range(total):
        page = doc.load_page(i)
        pix = page.get_pixmap(matrix=matrix)
        yield i, total, pix.tobytes("png")
    doc.close()


async def _ocr_image(client: httpx.AsyncClient, png_b64: str, model: str, prompt: str) -> str:
    """Call Ollama's native /api/generate with one image, return the text."""
    body = {
        "model": model,
        "prompt": prompt,
        "images": [png_b64],
        "stream": False,
        "options": {"num_ctx": NUM_CTX, "temperature": 0},
    }
    resp = await client.post(f"{OLLAMA_HOST}/api/generate", json=body, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    return resp.json().get("response", "").strip()


@app.post("/api/convert")
async def convert(
    file: UploadFile = File(...),
    model: str = Form(DEFAULT_MODEL),
    prompt: str = Form(DEFAULT_PROMPT),
    scale: float = Form(2.0),
):
    """Stream NDJSON events as each page is OCR'd.

    Event types:
      {"type": "meta",  "filename": str, "total": int, "kind": "pdf"|"image"}
      {"type": "page",  "index": int, "total": int, "markdown": str}
      {"type": "error", "message": str, "index": int?}
      {"type": "done"}
    """
    raw = await file.read()
    filename = file.filename or "upload"
    content_type = (file.content_type or "").lower()
    is_pdf = content_type == "application/pdf" or filename.lower().endswith(".pdf")

    async def stream():
        async with httpx.AsyncClient() as client:
            try:
                if is_pdf:
                    pages = list(_render_pdf_pages(raw, scale))
                    total = pages[0][1] if pages else 0
                    yield _ndjson({"type": "meta", "filename": filename, "total": total, "kind": "pdf"})
                    for index, _total, png in pages:
                        try:
                            b64 = base64.b64encode(png).decode()
                            md = await _ocr_image(client, b64, model, prompt)
                            yield _ndjson({"type": "page", "index": index, "total": total, "markdown": md})
                        except Exception as exc:  # noqa: BLE001
                            yield _ndjson({"type": "error", "index": index, "message": str(exc)})
                else:
                    # Treat as a single image.
                    yield _ndjson({"type": "meta", "filename": filename, "total": 1, "kind": "image"})
                    try:
                        b64 = base64.b64encode(raw).decode()
                        md = await _ocr_image(client, b64, model, prompt)
                        yield _ndjson({"type": "page", "index": 0, "total": 1, "markdown": md})
                    except Exception as exc:  # noqa: BLE001
                        yield _ndjson({"type": "error", "index": 0, "message": str(exc)})
            except Exception as exc:  # noqa: BLE001
                yield _ndjson({"type": "error", "message": f"Failed to read file: {exc}"})
            finally:
                yield _ndjson({"type": "done"})

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.get("/api/health")
async def health():
    """Check that Ollama is reachable and the model is present."""
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{OLLAMA_HOST}/api/tags", timeout=5)
            resp.raise_for_status()
            models = [m["name"] for m in resp.json().get("models", [])]
        return {"ok": True, "models": models, "default_model": DEFAULT_MODEL}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


@app.get("/")
async def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
