from dataclasses import dataclass
from datetime import date, time, timedelta
from io import BytesIO
from zipfile import ZipFile

from openpyxl import load_workbook
from pypdf import PdfReader

MAX_FILE_BYTES = 12 * 1024 * 1024
MAX_TEXT = 500_000
MAX_PAGES = 250


class DocumentError(ValueError):
    """A document cannot be opened or indexed as submitted."""


@dataclass(frozen=True)
class Passage:
    page: int
    text: str


def pdf_passages(data: bytes) -> list[Passage]:
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise DocumentError("This PDF is password-protected.")
        if len(reader.pages) > MAX_PAGES:
            raise DocumentError(f"Choose a PDF with at most {MAX_PAGES} pages.")

        passages = []
        characters = 0
        for page_number, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            characters += len(page_text)
            if characters > MAX_TEXT:
                raise DocumentError("The PDF contains too much text to index at once.")
            passages.extend(Passage(page_number, text) for text in split_passages(page_text))
    except DocumentError:
        raise
    except Exception as error:
        raise DocumentError("This PDF could not be read.") from error

    if not passages:
        raise DocumentError("This PDF has no selectable text. Use OCR before uploading a scan.")
    return passages


def split_passages(text: str, size: int = 900, overlap: int = 120):
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            boundary = text.rfind(" ", start + size // 2, end)
            if boundary != -1:
                end = boundary
        if chunk := text[start:end].strip():
            yield chunk
        if end == len(text):
            break
        start = end - overlap


def preview_workbook(data: bytes, selection: str | None = None, limit: int = 50) -> dict:
    try:
        with ZipFile(BytesIO(data)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 64 * 1024 * 1024:
                raise DocumentError("The expanded workbook exceeds 64 MB.")
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
        try:
            sheet_names = workbook.sheetnames
            name = sheet_names[0] if selection is None else selection
            if name not in sheet_names:
                raise DocumentError("The selected worksheet does not exist.")
            sheet = workbook[name]
            rows = [
                [str(value) if isinstance(value, (date, time, timedelta)) else value for value in row]
                for row in sheet.iter_rows(max_row=min(limit + 1, sheet.max_row or limit + 1),
                                           max_col=min(40, sheet.max_column or 40),
                                           values_only=True)
            ]
            return {
                "sheets": sheet_names, "sheet": name, "rows": rows[:limit],
                "truncated": len(rows) > limit or (sheet.max_column or 0) > 40,
            }
        finally:
            workbook.close()
    except DocumentError:
        raise
    except Exception as error:
        raise DocumentError("This XLSX workbook could not be read.") from error
