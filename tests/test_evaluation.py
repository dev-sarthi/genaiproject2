import json
import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from docdesk.documents import DocumentError, Passage
from docdesk.engines import GeminiEngine, LocalEngine, ProviderError
from docdesk.evaluation import EvaluationCase, evaluate, load_cases


def test_metrics_count_rank_two_and_miss():
    library = Mock()
    library.search.side_effect = [
        [Passage(1, "Station safety."), Passage(2, "Quiet hours are 21:00 to 06:00.")],
        [],
    ]
    cases = [
        EvaluationCase("When are quiet hours?", "Quiet hours are 21:00 to 06:00.",
                       "QUIET HOURS ARE\n21:00 to 06:00."),
        EvaluationCase("What is the radio frequency?", "154 MHz.", "154 MHz"),
    ]
    report = evaluate(library, "pdf-id", LocalEngine(), cases, limit=2)
    assert report["summary"] | {"mean_seconds": 0} == {
        "cases": 2, "hits": 1, "hit_rate": 0.5, "mean_reciprocal_rank": 0.25,
        "groundedness": 0.5, "correctness": 0.5, "mean_seconds": 0,
    }
    hit, miss = report["results"]
    assert hit["evidence_rank"] == 2 and hit["answer"].endswith("[2]")
    assert hit["sources"][1]["page"] == 2
    assert miss["evidence_rank"] is None and miss["answer"] is None


def test_local_grounding_and_correctness_are_independent():
    result = LocalEngine().judge(
        "What time?", "It starts at 07:00. [1]", "It starts at 08:00.",
        [Passage(1, "It starts at 07:00.")],
    )
    assert result == {"grounded": True, "correct": False}


def test_gemini_judge_validates_structured_response():
    models = Mock()
    models.generate_content.return_value = SimpleNamespace(text='{"grounded":false,"correct":true}')
    engine = GeminiEngine("", model="test-flash", embedding_model="test-embed",
                          client=SimpleNamespace(models=models))
    request = ("When?", "At 07:00.", "07:00.", [Passage(1, "No schedule is listed.")])
    assert engine.judge(*request) == {"grounded": False, "correct": True}
    call = models.generate_content.call_args.kwargs
    assert call["config"].response_mime_type == "application/json"
    assert json.loads(call["contents"])["reference_answer"] == "07:00."
    models.generate_content.return_value.text = '{"grounded":1,"correct":false}'
    with pytest.raises(ProviderError, match="invalid evaluation"):
        engine.judge(*request)


@pytest.mark.parametrize("data", ["{", "[]", '[{"question":"Q","reference_answer":"A","evidence":0}]'])
def test_invalid_benchmark(data, tmp_path):
    path = tmp_path / "cases.json"
    path.write_text(data, encoding="utf-8")
    with pytest.raises(DocumentError):
        load_cases(path)


def test_bundled_benchmark_cli(tmp_path):
    environment = {**os.environ, "DOCDESK_DATA_DIR": str(tmp_path)}
    result = subprocess.run(
        [sys.executable, "-m", "docdesk", "evaluate", "--format", "json"],
        env=environment, check=True, capture_output=True, text=True,
    )
    report = json.loads(result.stdout)
    assert report["summary"]["hits"] == report["summary"]["cases"] == 4
    assert report["summary"]["correctness"] == report["summary"]["groundedness"] == 1
