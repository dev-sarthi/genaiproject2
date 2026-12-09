import argparse
import json
import os
from pathlib import Path

from . import EXAMPLES, create_app
from .documents import DocumentError, MAX_FILE_BYTES, preview_workbook
from .engines import ProviderError, configured_engines
from .evaluation import evaluate, format_report, load_cases
from .library import Library


def read_file(path):
    with path.open("rb") as file:
        data = file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise DocumentError("Choose a file no larger than 12 MB.")
    return data


def main():
    parser = argparse.ArgumentParser(prog="python -m docdesk")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="start the local web workspace")
    serve.add_argument("--port", type=int, default=8000)
    index = commands.add_parser("index", help="import and index a PDF")
    index.add_argument("pdf", type=Path)
    search = commands.add_parser("search", help="retrieve source passages")
    search.add_argument("document", help="document ID from index or list")
    search.add_argument("question")
    search.add_argument("--limit", type=int, default=3)
    ask = commands.add_parser("ask", help="start an interactive PDF question session")
    ask.add_argument("document", help="document ID from index or list")
    benchmark = commands.add_parser("evaluate", help="benchmark PDF retrieval and answer quality")
    benchmark.add_argument("pdf", type=Path, nargs="?", help="custom PDF (requires --cases)")
    benchmark.add_argument("--cases", type=Path, help="JSON benchmark cases")
    benchmark.add_argument("--limit", type=int, choices=range(1, 11), metavar="1-10", default=3)
    benchmark.add_argument("--format", choices=["text", "json"], default="text")
    for command in (index, search, ask, benchmark):
        command.add_argument("--engine", choices=["local", "gemini"], default="local")
    commands.add_parser("list", help="list the documents in the library")
    workbook = commands.add_parser("workbook", help="list sheets and preview worksheet rows")
    workbook.add_argument("xlsx", type=Path)
    workbook.add_argument("--sheet")
    args = parser.parse_args()

    try:
        if args.command == "workbook":
            print(json.dumps(preview_workbook(read_file(args.xlsx), args.sheet), indent=2))
            return
        engines = configured_engines()
        if args.command == "serve":
            create_app(engines=engines).run(host="127.0.0.1", port=args.port)
            return
        library = Library(Path(os.getenv("DOCDESK_DATA_DIR", ".docdesk")))
        if args.command == "list":
            for document in library.list():
                print(document["id"], document["name"])
            return
        if args.engine not in engines:
            raise DocumentError("Set GEMINI_API_KEY to use Gemini.")
        engine = engines[args.engine]
        if args.command == "index":
            document = library.add(args.pdf.name, read_file(args.pdf))
            passages, _ = library.load(document["id"], engine)
            print(f'{document["id"]}  {document["name"]}  ({len(passages)} passages)')
        elif args.command == "search":
            print_sources(library.search(args.document, args.question, engine, args.limit))
        elif args.command == "evaluate":
            if args.pdf and not args.cases:
                raise DocumentError("A custom PDF requires a benchmark file passed with --cases.")
            pdf = args.pdf or EXAMPLES / "Field Station Guide.pdf"
            cases = load_cases(args.cases or EXAMPLES / "field-station-benchmark.json")
            document = library.add(pdf.name, read_file(pdf))
            report = evaluate(library, document["id"], engine, cases, args.limit)
            print(json.dumps(report, indent=2) if args.format == "json" else format_report(report))
        else:
            print("Ask a question about your PDF. Type exit to finish.")
            while True:
                question = input("> ").strip()
                if question.casefold() == "exit":
                    break
                if question:
                    hits = library.search(args.document, question, engine)
                    print(engine.answer(question, hits) if hits else "No matching passages were found.")
                    if hits:
                        print_sources(hits)
    except (DocumentError, ProviderError, OSError) as error:
        parser.exit(1, f"{error}\n")
    except (EOFError, KeyboardInterrupt):
        print()


def print_sources(hits):
    if not hits:
        print("No matching passages were found.")
    for index, hit in enumerate(hits, start=1):
        print(f"\n[{index}] Page {hit.page}\n{hit.text}")


if __name__ == "__main__":
    main()
