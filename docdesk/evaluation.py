from dataclasses import asdict, dataclass
import json
from statistics import mean
from time import perf_counter

from .documents import DocumentError
from .engines import normalized_text


@dataclass(frozen=True)
class EvaluationCase:
    question: str
    reference_answer: str
    evidence: str


def load_cases(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise DocumentError("The benchmark file must contain valid UTF-8 JSON.") from error
    if not isinstance(data, list) or not data:
        raise DocumentError("The benchmark must contain a nonempty JSON array of cases.")

    cases = []
    fields = ("question", "reference_answer", "evidence")
    for index, row in enumerate(data, start=1):
        if not isinstance(row, dict) or any(
            not isinstance(row.get(field), str) or not row[field].strip() for field in fields
        ):
            raise DocumentError(f"Case {index} requires a question, reference_answer, and evidence.")
        if len(row["question"].strip()) > 1000:
            raise DocumentError(f"The question in case {index} must be at most 1,000 characters.")
        cases.append(EvaluationCase(*(row[field].strip() for field in fields)))
    return cases


def evaluate(library, document_id, engine, cases, limit):
    library.load(document_id, engine)
    results = []
    for case in cases:
        started = perf_counter()
        hits = library.search(document_id, case.question, engine, limit)
        answer = engine.answer(case.question, hits) if hits else None
        seconds = perf_counter() - started

        needle = normalized_text(case.evidence)
        rank = next((i for i, hit in enumerate(hits, start=1)
                     if needle in normalized_text(hit.text)), None)
        grades = engine.judge(case.question, answer, case.reference_answer, hits) if answer else {
            "grounded": False, "correct": False,
        }
        results.append({
            **asdict(case), **grades, "answer": answer, "evidence_rank": rank,
            "reciprocal_rank": 1 / rank if rank else 0, "seconds": seconds,
            "sources": [asdict(hit) for hit in hits],
        })

    return {
        "document_id": document_id,
        "engine": engine.label,
        "top_k": limit,
        "summary": {
            "cases": len(results),
            "hits": sum(row["evidence_rank"] is not None for row in results),
            "hit_rate": mean(row["evidence_rank"] is not None for row in results),
            "mean_reciprocal_rank": mean(row["reciprocal_rank"] for row in results),
            "groundedness": mean(row["grounded"] for row in results),
            "correctness": mean(row["correct"] for row in results),
            "mean_seconds": mean(row["seconds"] for row in results),
        },
        "results": results,
    }


def format_report(report):
    lines = [f'{report["engine"]} evaluation (top {report["top_k"]})']
    for row in report["results"]:
        rank = row["evidence_rank"] or "miss"
        answer = row["answer"] or "No matching passages were found."
        grounded = "yes" if row["grounded"] else "no"
        correct = "yes" if row["correct"] else "no"
        lines.extend([
            "", row["question"], f"  Answer: {answer}",
            f"  Evidence rank: {rank} | RR: {row['reciprocal_rank']:.2f} | "
            f"Grounded: {grounded} | Correct: {correct} | {row['seconds']:.3f}s",
        ])
        if row["sources"]:
            lines.append(f"  First source (page {row['sources'][0]['page']}): "
                         f"{normalized_excerpt(row['sources'][0]['text'])}")
    summary = report["summary"]
    lines.extend([
        "", f"Hit rate: {summary['hits']}/{summary['cases']} ({summary['hit_rate']:.1%})",
        f"Mean reciprocal rank: {summary['mean_reciprocal_rank']:.3f}",
        f"Groundedness: {summary['groundedness']:.1%}",
        f"Correctness: {summary['correctness']:.1%}",
        f"Mean retrieval and answer time: {summary['mean_seconds']:.3f}s",
    ])
    return "\n".join(lines)


def normalized_excerpt(text):
    flattened = " ".join(text.split())
    return f"{flattened[:200]}..." if len(flattened) > 200 else flattened
