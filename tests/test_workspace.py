from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

from httpx2 import ConnectError
from pypdf import PdfWriter
import pytest

from docdesk import EXAMPLES, create_app
from docdesk.engines import GeminiEngine, LocalEngine


@pytest.fixture
def client(tmp_path):
    return create_app(data_dir=tmp_path, engines={"local": LocalEngine()}).test_client()


def example(client):
    return client.post("/api/documents/example").get_json()["id"]


def question(client, document, **overrides):
    payload = {"document_id": document, "question": "What are the station's quiet hours?"}
    return client.post("/api/query", json=payload | overrides)


def test_pdf_answer_and_search(client):
    document = example(client)
    answer = question(client, document).get_json()
    assert "21:00" in answer["answer"] and "[1]" in answer["answer"]
    assert answer["sources"][0]["page"] == 2
    search = question(client, document, operation="search", limit=1).get_json()
    assert search["answer"] is None and len(search["sources"]) == 1


def test_duplicate_removal_and_persistence(client, tmp_path):
    document = example(client)
    duplicate = client.post("/api/documents", data={
        "file": (BytesIO((EXAMPLES / "Field Station Guide.pdf").read_bytes()), "copy.pdf"),
    })
    assert duplicate.get_json()["id"] == document
    assert question(client, document).status_code == 200
    reopened = create_app(data_dir=tmp_path, engines={"local": LocalEngine()}).test_client()
    assert len(reopened.get("/api/documents").get_json()) == 1
    assert question(reopened, document).get_json() == question(client, document).get_json()
    assert reopened.delete(f"/api/documents/{document}").status_code == 204
    assert reopened.get("/api/documents").get_json() == []
    assert question(reopened, document).status_code == 400


def test_out_of_context_and_invalid_queries(client):
    document = example(client)
    assert question(client, document, question="Archaeopteryx").get_json()["sources"] == []
    assert question(client, document, question=" ").status_code == 400
    assert question(client, document, engine="gemini").status_code == 400
    assert question(client, document, engine=[]).status_code == 400
    assert question(client, document, limit=0).status_code == 400


def test_broken_and_empty_pdf(client):
    corrupt = client.post("/api/documents", data={"file": (BytesIO(b"invalid"), "broken.pdf")})
    assert corrupt.status_code == 400
    pdf = PdfWriter()
    pdf.add_blank_page(width=612, height=792)
    buffer = BytesIO()
    pdf.write(buffer)
    buffer.seek(0)
    empty = client.post("/api/documents", data={"file": (buffer, "scan.pdf")})
    assert empty.status_code == 400
    assert "selectable text" in empty.get_json()["error"]


def test_workbook_upload_and_sheet_selection(client):
    sample = client.get("/api/workbooks/example").get_json()
    assert sample["sheets"] == ["Supplies", "Schedule"]
    data = (EXAMPLES / "Field Station Inventory.xlsx").read_bytes()
    response = client.post("/api/workbooks/preview", data={
        "file": (BytesIO(data), "inventory.xlsx"), "sheet": "Schedule",
    })
    assert response.get_json()["rows"][1] == ["Trail survey", "Monday", "08:30"]
    assert client.get("/api/workbooks/example?sheet=missing").status_code == 400


def test_gemini_round_trip_and_cached_vectors(tmp_path):
    embed_calls = []
    prompts = []

    class Models:
        def embed_content(self, *, model, contents, config):
            embed_calls.append((model, len(contents), config.task_type))
            vectors = []
            for text in contents:
                value = [1, 0] if "quiet hours" in text.lower() else [0, 1]
                vectors.append(SimpleNamespace(values=value + [0] * 766))
            return SimpleNamespace(embeddings=vectors)

        def generate_content(self, *, model, contents, config):
            prompts.append((model, contents, config.system_instruction))
            return SimpleNamespace(text="Quiet hours start at 21:00. [1]")

    engine = GeminiEngine("", model="test-flash", embedding_model="test-embed",
                          client=SimpleNamespace(models=Models()))
    app = create_app(data_dir=tmp_path, engines={"local": LocalEngine(), "gemini": engine})
    client = app.test_client()
    document = example(client)
    result = question(client, document, engine="gemini").get_json()
    assert result["sources"][0]["page"] == 2
    assert result["answer"] == "Quiet hours start at 21:00. [1]"
    assert "21:00" in prompts[0][1] and prompts[0][0] == "test-flash"
    question(client, document, engine="gemini", operation="search")
    assert [call[2] for call in embed_calls] == [
        "RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY", "RETRIEVAL_QUERY",
    ]
    assert len(prompts) == 1


def test_gemini_connection_failure_has_a_public_error(tmp_path):
    models = Mock()
    models.embed_content.side_effect = ConnectError("internal connection details")
    engine = GeminiEngine("", model="test-flash", embedding_model="test-embed",
                          client=SimpleNamespace(models=models))
    client = create_app(data_dir=tmp_path, engines={"gemini": engine}).test_client()
    response = question(client, example(client), engine="gemini")
    assert response.status_code == 502
    assert response.get_json() == {"error": "Could not reach Gemini for embeddings."}
