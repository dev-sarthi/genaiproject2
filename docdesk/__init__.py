from dataclasses import asdict
from pathlib import Path
import os

from flask import Flask, jsonify, render_template, request

from .documents import DocumentError, MAX_FILE_BYTES, preview_workbook
from .engines import ProviderError, configured_engines
from .library import Library

EXAMPLES = Path(__file__).with_name("examples")


def create_app(*, data_dir=None, engines=None):
    if engines is None:
        engines = configured_engines()
    library = Library(Path(data_dir or os.getenv("DOCDESK_DATA_DIR", ".docdesk")))
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_FILE_BYTES + 64 * 1024

    @app.after_request
    def response_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.errorhandler(DocumentError)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(ProviderError)
    def provider_error(error):
        return jsonify(error=str(error)), 502

    @app.errorhandler(413)
    def too_large(error):
        return jsonify(error="Choose a file no larger than 12 MB."), 413

    def upload(extension):
        file = request.files.get("file")
        name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1] if file else ""
        if Path(name).suffix.lower() != extension:
            raise DocumentError(f"Choose a {extension.upper()[1:]} file.")
        data = file.stream.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise DocumentError("Choose a file no larger than 12 MB.")
        return name, data

    @app.get("/")
    def home():
        return render_template("index.html", gemini="gemini" in engines)

    @app.get("/api/documents")
    def documents():
        return jsonify(library.list())

    @app.post("/api/documents")
    def add_document():
        name, data = upload(".pdf")
        return jsonify(library.add(name, data)), 201

    @app.post("/api/documents/example")
    def add_example():
        example = EXAMPLES / "Field Station Guide.pdf"
        return jsonify(library.add(example.name, example.read_bytes())), 201

    @app.delete("/api/documents/<document_id>")
    def remove_document(document_id):
        library.remove(document_id)
        return "", 204

    @app.post("/api/query")
    def query():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise DocumentError("Send a question and document as JSON.")
        document_id = payload.get("document_id")
        question = payload.get("question")
        mode = payload.get("engine", "local")
        operation = payload.get("operation", "answer")
        limit = payload.get("limit", 3)
        if not isinstance(mode, str) or mode not in engines:
            raise DocumentError("The selected answer engine is unavailable.")
        if not isinstance(document_id, str) or not isinstance(question, str):
            raise DocumentError("Choose a document and enter a question.")
        if operation not in ("answer", "search") or type(limit) is not int:
            raise DocumentError("Choose a supported operation and a whole number of sources.")
        engine = engines[mode]
        hits = library.search(document_id, question, engine, limit)
        answer = None
        if operation == "answer":
            answer = (engine.answer(question.strip(), hits) if hits
                      else "No matching passages were found in this PDF.")
        return jsonify(answer=answer, sources=[asdict(hit) for hit in hits], engine=engine.label)

    @app.post("/api/workbooks/preview")
    def workbook_preview():
        _, data = upload(".xlsx")
        return jsonify(preview_workbook(data, request.form.get("sheet")))

    @app.get("/api/workbooks/example")
    def workbook_example():
        data = (EXAMPLES / "Field Station Inventory.xlsx").read_bytes()
        return jsonify(preview_workbook(data, request.args.get("sheet")))

    return app
