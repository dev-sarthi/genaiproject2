from collections import defaultdict
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
import json
import sqlite3

from .documents import DocumentError, MAX_FILE_BYTES, Passage, pdf_passages


class Library:
    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "library.sqlite3"
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, passages TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS indexes (
                    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    engine TEXT NOT NULL, vectors TEXT NOT NULL,
                    PRIMARY KEY (document_id, engine)
                );
            """)

    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def add(self, name, data):
        if len(data) > MAX_FILE_BYTES:
            raise DocumentError("Choose a file no larger than 12 MB.")
        document_id = sha256(data).hexdigest()
        with closing(self.connect()) as db, db:
            existing = db.execute("SELECT name FROM documents WHERE id = ?", (document_id,)).fetchone()
            if existing:
                return {"id": document_id, "name": existing["name"]}
            passages = pdf_passages(data)
            db.execute("INSERT OR IGNORE INTO documents VALUES (?, ?, ?)", (
                document_id, name, json.dumps([asdict(passage) for passage in passages]),
            ))
            saved = db.execute("SELECT name FROM documents WHERE id = ?", (document_id,)).fetchone()
        return {"id": document_id, "name": saved["name"]}

    def list(self):
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute("SELECT id, name FROM documents ORDER BY name, id")]

    def remove(self, document_id):
        with closing(self.connect()) as db, db:
            if db.execute("DELETE FROM documents WHERE id = ?", (document_id,)).rowcount == 0:
                raise DocumentError("This document is no longer in the library.")

    def load(self, document_id, engine):
        with closing(self.connect()) as db:
            row = db.execute("""
                SELECT documents.passages, indexes.vectors
                FROM documents LEFT JOIN indexes ON indexes.document_id = documents.id
                AND indexes.engine = ? WHERE documents.id = ?
            """, (engine.index_key, document_id)).fetchone()
        if row is None:
            raise DocumentError("Choose a PDF from the library.")
        passages = [Passage(**item) for item in json.loads(row["passages"])]
        if row["vectors"] is not None:
            return passages, json.loads(row["vectors"])
        vectors = engine.embed([item.text for item in passages])
        with closing(self.connect()) as db, db:
            db.execute("""
                INSERT OR IGNORE INTO indexes
                SELECT id, ?, ? FROM documents WHERE id = ?
            """, (engine.index_key, json.dumps(vectors), document_id))
        return passages, vectors

    def search(self, document_id, question, engine, limit=3):
        question = question.strip()
        if not 1 <= len(question) <= 1000:
            raise DocumentError("Enter a question between 1 and 1,000 characters.")
        if not 1 <= limit <= 10:
            raise DocumentError("Choose between 1 and 10 sources.")
        passages, vectors = self.load(document_id, engine)
        query, = engine.embed([question], query=True)
        ranked = sorted(zip(engine.rank(query, vectors), passages, strict=True),
                        key=lambda match: match[0], reverse=True)
        hits = []
        seen = defaultdict(set)
        for score, passage in ranked:
            if score <= 0:
                break
            if passage.text not in seen[passage.page]:
                hits.append(passage)
                seen[passage.page].add(passage.text)
            if len(hits) == limit:
                break
        return hits
