# DocDesk

DocDesk is a local document workspace for PDF search, source-grounded questions, and Excel inspection. It includes an original field station guide and inventory workbook so you can try both workflows immediately.

## Features

- Import and manage text-based PDFs. Search ranked passages or ask a question and expand the numbered page references.
- Use local search with no account or API key, or enable semantic retrieval and generated answers through Google Gemini.
- Reopen your PDF library and its cached indexes after a restart. Identical PDFs share a single library entry.
- Open an XLSX workbook, switch worksheets, and preview up to 50 rows and 40 columns with cell coordinates.
- Index PDFs, retrieve passages, ask questions interactively, and inspect workbooks from the command line.

## Quick start

Use Python 3.12 or 3.13. Create a virtual environment from the repository root:

```sh
python -m venv .venv
```

Activate it with `.venv\Scripts\Activate.ps1` in Windows PowerShell or `source .venv/bin/activate` on macOS and Linux. Then run:

```sh
python -m pip install -r requirements.txt
python -m docdesk serve
```

Open [DocDesk on your computer](http://127.0.0.1:8000). Select **Load example PDF** and ask **What are the station’s quiet hours?** Open **Excel preview** to browse the example inventory. Use `--port 8080` to change the port.

### Gemini setup

Copy `.env.example` to `.env` and set `GEMINI_API_KEY` with a key from [Google AI Studio](https://aistudio.google.com/apikey). Restart DocDesk and choose **Gemini** in the answer engine menu. `GOOGLE_API_KEY` also works. The default models are `gemini-embedding-001` and `gemini-flash-latest`. Override them with `GEMINI_EMBED_MODEL` and `GEMINI_CHAT_MODEL`. The embedding endpoint must support retrieval task types, text batches, and 768-dimensional output.

Gemini receives the PDF text chunks when it first indexes a file and receives each question and its retrieved excerpts during answer generation. API quotas or charges may apply. Local search ranks passages and quotes a matching excerpt using SQLite and Python only. Each question is evaluated independently.

### Command-line usage

```sh
python -m docdesk index "docdesk/examples/Field Station Guide.pdf"
python -m docdesk list
python -m docdesk search DOCUMENT_ID "What are the station's quiet hours?"
python -m docdesk ask DOCUMENT_ID
python -m docdesk workbook "docdesk/examples/Field Station Inventory.xlsx" --sheet Supplies
```

Replace `DOCUMENT_ID` with the ID printed by `index` or `list`. Use `--engine gemini` with `index`, `search`, or `ask` after configuring a key. Type `exit` to end an interactive session.

## Architecture

| Component | Technology and role |
| --- | --- |
| Browser | HTML, CSS, and JavaScript for the library, source excerpts, and worksheet preview |
| Web API | Flask endpoints for document imports, queries, deletion, and workbook previews |
| Document parsing | pypdf for page text and openpyxl for cached XLSX cell values |
| Persistence | SQLite for text passages and indexes, separated by document and engine |
| Retrieval and answers | Local term ranking with exact excerpts, or the Google Gen AI SDK with cosine similarity and generated answers |

DocDesk is designed for one user on a local machine and binds to `127.0.0.1` by default. It stores extracted PDF text and indexes in `.docdesk`, configurable with `DOCDESK_DATA_DIR`. Uploaded spreadsheets are processed on request. PDF uploads support selectable text and are capped at 12 MB and 250 pages. Apply OCR first for image-only scans. Workbook previews use the values cached in the file by the spreadsheet application.

## Tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The suite uses temporary databases and the bundled examples. It exercises local workflows and the Gemini request and response contract using a fake provider. A live Gemini check requires an API key.

## Attribution

DocDesk independently implements the PDF and workbook workflows demonstrated in [kjaid0341-creator/project-6](https://github.com/kjaid0341-creator/project-6). The reference has no published license. This repository contains original code and original sample documents.
