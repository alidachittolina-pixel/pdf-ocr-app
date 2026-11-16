# PDF / Image → Markdown OCR

A small local web app: drop in a PDF or image, each page is rasterized and sent to
your local **GLM-OCR** model on Ollama, and the extracted Markdown streams back next
to the source document.

- **Left pane:** the real PDF (rendered with pdf.js) or your uploaded image.
- **Right pane:** per-page Markdown, streaming in as each page finishes, with
  rendered/raw toggle, copy-all, and download as `.md`.
- Drag & drop anywhere, or click **Open file**. PDFs and images both work.

## Requirements

- [Ollama](https://ollama.ai) running locally with the model pulled:
  ```bash
  ollama pull glm-ocr:latest
  ```
- Python 3.11 or newer recommended

## Setup

From the project folder, create an isolated Python environment (macOS/Linux):

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run

```bash
python server.py
```

Keep the terminal and Ollama running, then open **http://localhost:8000** in your
browser. Use **Open file** or drag a PDF/image into the page. Download the result
with **Download .md**.

On subsequent runs, activate the environment before starting the server:

```bash
source .venv/bin/activate
python server.py
```

The frontend is served by the Python app; do not open `static/index.html` directly.
GitHub stores this source code. Uploading it to GitHub does not start the app,
and GitHub Pages cannot run the Python backend.

## Project files

```text
pdf-ocr-app/
├── README.md
├── requirements.txt
├── server.py
├── .gitignore
└── static/
    └── index.html
```

## Local processing and internet access

By default, OCR requests go to Ollama on this computer at
`http://localhost:11434`. Running the downloaded GLM-OCR model locally does not
require a paid OCR API or cloud hosting. The app uses your computer's resources.

The frontend loads pdf.js and marked from cdnjs, so internet access is needed
for those browser libraries unless they are already cached. Model and Python
package installation also require downloads. Changing `OLLAMA_HOST` sends OCR
requests to the configured server instead.

Keep personal documents and generated OCR output out of the repository.

## How it works

1. The browser sends the uploaded file to `POST /api/convert`.
2. The backend rasterizes each PDF page to PNG with PyMuPDF (images are used as-is).
3. Each page image is sent to Ollama's native `/api/generate` endpoint with
   `num_ctx: 16384` to allow space for image tokens and recognized text.
4. Results stream back to the browser as NDJSON, one line per page.

## Configuration

Override with environment variables (or the Model/Prompt/Scale fields in the UI):

| Variable        | Default              | Meaning                                  |
|-----------------|----------------------|------------------------------------------|
| `OLLAMA_HOST`   | `http://localhost:11434` | Ollama server URL                     |
| `OCR_MODEL`     | `glm-ocr:latest`     | Model name                               |
| `OCR_PROMPT`    | `Text Recognition:`  | Prompt (also `Table Recognition:`, `Figure Recognition:`) |
| `OCR_NUM_CTX`   | `16384`              | Context window for the OCR request       |
| `OCR_TIMEOUT`   | `600`                | Per-page request timeout (seconds)       |

The **Scale** field controls PDF rasterization resolution (higher = sharper but slower).
