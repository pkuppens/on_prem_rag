"""CLI for RAG evaluation.

Run: uv run evaluate-rag --dataset path/to/benchmark.json [--output out] [--configs dense hybrid]

Each run is also appended to a JSONL history file (default tmp/eval-runs/history.jsonl; see history.py).
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

from backend.evaluation.history import DEFAULT_HISTORY_PATH, append_history, build_history_rows


def _format_markdown(reports: dict[str, dict]) -> str:
    """Format the report of each embedding model as one markdown table; the model column appears when comparing."""
    comparing = len(reports) > 1
    columns = (["Embedding model"] if comparing else []) + ["Strategy", "MRR", "Recall@5", "Hit@5", "Precision@5"]
    if comparing:
        columns += ["Index ms", "Query ms"]
    lines = ["## RAG Evaluation Report", "", f"| {' | '.join(columns)} |", "|" + "---|" * len(columns)]
    for model, report in reports.items():
        for config_name, data in report.items():
            agg = data.get("aggregates", {})
            values = [f"{agg.get(key, 0):.4f}" for key in ("mrr", "recall_at_5", "hit_at_5", "precision_at_5")]
            if comparing:
                values += [f"{agg.get(key, 0):.1f}" for key in ("index_ms", "mean_query_ms")]
            cells = ([model] if comparing else []) + [config_name, *values]
            lines.append(f"| {' | '.join(cells)} |")
    return "\n".join(lines)


def _embedding_model_name() -> str:
    """Return the embedding model of the parameter set the default retrieval factory uses."""
    from backend.rag_pipeline.config.parameter_sets import DEFAULT_PARAM_SET_NAME, get_param_set

    return get_param_set(DEFAULT_PARAM_SET_NAME).embedding.model_name


def main() -> int:
    """Run evaluation CLI."""
    parser = argparse.ArgumentParser(description="Evaluate RAG retrieval on a benchmark dataset")
    parser.add_argument(
        "--dataset",
        "-d",
        required=True,
        help="Path to benchmark JSON file (question, ground_truth_contexts)",
    )
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="Output base path (creates .json and .md). Default: print JSON to stdout",
    )
    parser.add_argument(
        "--configs",
        "-c",
        nargs="+",
        default=None,
        help="Configs to compare (default: dense sparse hybrid)",
    )
    parser.add_argument(
        "--embedding-models",
        nargs="+",
        default=None,
        help="Compare these embedding models; each indexes --corpus into its own temporary store",
    )
    parser.add_argument(
        "--corpus",
        default=None,
        help="Folder with the documents to index when comparing embedding models",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        help="Retrieval top-k (default: 5)",
    )
    parser.add_argument(
        "--history",
        default=str(DEFAULT_HISTORY_PATH),
        help=f"JSONL file each run is appended to (default: {DEFAULT_HISTORY_PATH.as_posix()})",
    )
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="Do not record this run in the history file",
    )
    args = parser.parse_args()

    if bool(args.embedding_models) != bool(args.corpus):
        parser.error("--embedding-models and --corpus go together")

    from backend.evaluation.runner import compare_embedding_models, run_evaluation

    try:
        if args.embedding_models:
            reports = compare_embedding_models(args.dataset, args.corpus, args.embedding_models, args.configs, args.top_k)
            report = reports
        else:
            report = run_evaluation(dataset_path=args.dataset, configs=args.configs, top_k=args.top_k)
            reports = {_embedding_model_name(): report}
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        raise

    json_str = json.dumps(report, indent=2)
    if args.output:
        out_base = Path(args.output)
        out_base.parent.mkdir(parents=True, exist_ok=True)
        json_path = out_base.with_suffix(".json") if out_base.suffix != ".json" else out_base
        md_path = json_path.with_suffix(".md")
        json_path.write_text(json_str, encoding="utf-8")
        md_path.write_text(_format_markdown(reports), encoding="utf-8")
        print(f"Wrote {json_path} and {md_path}")
    else:
        print(json_str)

    if not args.no_history:
        run_id = str(uuid.uuid4())
        rows = [
            row
            for model, model_report in reports.items()
            for row in build_history_rows(
                model_report, dataset=Path(args.dataset).name, embedding_model=model, top_k=args.top_k, run_id=run_id
            )
        ]
        history_path = append_history(rows, args.history)
        # stderr, so stdout stays the plain JSON report
        print(f"Recorded run {run_id} in {history_path}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
