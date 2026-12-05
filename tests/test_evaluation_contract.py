"""Contract tests for the ``evaluate-rag`` command.

Scenarios of openspec/specs/retrieval-evaluation/spec.md (SR-012, SSR-EVAL-001). The command, runner, metrics and
retrieval over an embedded vector store are real; embeddings count a few known words.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from backend.evaluation.cli import main
from backend.evaluation.history import read_history
from backend.evaluation.metrics import recall_at_k
from backend.ingestion.domain.value_objects import Chunk
from backend.ingestion.infrastructure.vector_store import get_vector_store_write
from backend.retrieval.infrastructure.vector_store_config import VectorStoreConfig

DOSING = "Ibuprofen is taken as one tablet of 400 mg with food."
SLEEP = "Regular sleep schedules improve sleep quality in adults."


class WordCountEmbedder:
    def get_text_embedding(self, text: str) -> list[float]:
        words = text.lower().split()
        return [float(words.count(word)) for word in ("ibuprofen", "sleep")] + [0.1]


@pytest.fixture
def bench(tmp_path, monkeypatch):
    """A two question benchmark over a store holding both passages; ``run`` evaluates it."""
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "vectors"))
    monkeypatch.setenv("CHROMA_COLLECTION", "bench")
    chunks = [Chunk(text=text, document_name=f"{i}.txt", document_id=f"{i}.txt_0") for i, text in enumerate((DOSING, SLEEP))]
    get_vector_store_write(VectorStoreConfig()).store_chunks(
        chunks, [WordCountEmbedder().get_text_embedding(c.text) for c in chunks]
    )
    dataset = tmp_path / "bench.json"
    dataset.write_text(
        json.dumps(
            [
                {"question": "ibuprofen", "ground_truth_contexts": [DOSING]},
                {"question": "sleep", "ground_truth_contexts": [SLEEP]},
            ]
        ),
        encoding="utf-8",
    )
    history = tmp_path / "history.jsonl"

    def run(*options: str) -> int:
        argv = ["evaluate-rag", "--dataset", str(dataset), "--history", str(history), "--top-k", "1", *options]
        with (
            patch("sys.argv", argv),
            patch("backend.rag_pipeline.utils.embedding_model_utils.get_embedding_model", return_value=WordCountEmbedder()),
            patch("backend.rag_pipeline.core.vector_store.get_vector_store_manager") as manager,
        ):
            manager.return_value.config = VectorStoreConfig()
            return main()

    run.history = history
    run.folder = tmp_path
    return run


@pytest.mark.requirement("retrieval-evaluation", "Benchmark run")
def test_report_per_strategy(bench, capsys):
    assert bench("--configs", "dense", "sparse") == 0

    report = json.loads(capsys.readouterr().out)
    assert set(report) == {"dense", "sparse"}
    for strategy in report.values():
        assert [r["question"] for r in strategy["results"]] == ["ibuprofen", "sleep"]
        assert strategy["aggregates"] == {"mrr": 1.0, "recall_at_5": 1.0, "hit_at_5": 1.0, "precision_at_5": 1.0, "num_queries": 2}


@pytest.mark.requirement("retrieval-evaluation", "Report files")
def test_report_files(bench):
    out = bench.folder / "out" / "report"

    assert bench("--configs", "dense", "--output", str(out)) == 0

    assert json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))["dense"]["aggregates"]["num_queries"] == 2
    assert "| dense | 1.0000 |" in out.with_suffix(".md").read_text(encoding="utf-8")


@pytest.mark.requirement("retrieval-evaluation", "Run history")
def test_history(bench):
    bench("--configs", "dense", "sparse")
    bench("--configs", "dense", "--no-history")

    rows = read_history(bench.history)

    assert [row["retrieval_config"] for row in rows] == ["dense", "sparse"]
    assert len({row["run_id"] for row in rows}) == 1


@pytest.mark.requirement("retrieval-evaluation", "Short passages")
@pytest.mark.parametrize(("expected", "recall"), [(["E11"], 0.0), (["E11", DOSING], 1.0), (["E11", SLEEP], 0.0)])
def test_short_passages_are_not_found(expected, recall):
    assert recall_at_k([{"text": DOSING}], expected, 5) == recall


@pytest.mark.requirement("retrieval-evaluation", "Missing benchmark")
def test_missing_benchmark(capsys):
    with patch("sys.argv", ["evaluate-rag", "--dataset", "no-such-file.json", "--no-history"]):
        assert main() == 1

    assert "no-such-file.json" in capsys.readouterr().err
