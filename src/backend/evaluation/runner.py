"""Evaluation runner: runs retrieval over a dataset and computes metrics.

Loads benchmark JSON, runs each config (dense, sparse, hybrid) against
each question, computes Precision@5, Recall@5, MRR, Hit@5.
"""

from __future__ import annotations

import json
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from backend.evaluation.metrics import (
    EvaluationResult,
    compute_aggregates,
    hit_rate_at_k,
    mrr,
    precision_at_k,
    recall_at_k,
)
from backend.retrieval.application.search_service import create_retrieval_service
from backend.retrieval.infrastructure.vector_store_config import VectorStoreConfig


def evaluate_retrieval(
    dataset: list[dict[str, Any]],
    retrieve_fn: Callable[[str, int], list[dict[str, Any]]],
    top_k: int = 5,
) -> list[EvaluationResult]:
    """Evaluate retrieval over a dataset.

    Args:
        dataset: List of items with 'question' and 'ground_truth_contexts'.
        retrieve_fn: Callable(query, top_k) -> list of chunk dicts with 'text'.
        top_k: Number of chunks to retrieve per query.

    Returns:
        List of EvaluationResult, one per dataset item.
    """
    results: list[EvaluationResult] = []
    for item in dataset:
        question = item.get("question", "")
        gt = item.get("ground_truth_contexts", [])
        if not question or not gt:
            continue
        retrieved = retrieve_fn(question, top_k)
        results.append(
            EvaluationResult(
                question=question,
                precision_at_5=precision_at_k(retrieved, gt, top_k),
                recall_at_5=recall_at_k(retrieved, gt, top_k),
                mrr=mrr(retrieved, gt),
                hit_at_5=hit_rate_at_k(retrieved, gt, top_k),
            )
        )
    return results


def run_evaluation(
    dataset_path: str | Path,
    configs: list[str] | None = None,
    retrieve_fn_factory: Callable[[str], Callable[[str, int], list[dict[str, Any]]]] | None = None,
    top_k: int = 5,
) -> dict[str, dict[str, Any]]:
    """Run evaluation for multiple configs and return results.

    Args:
        dataset_path: Path to JSON benchmark file.
        configs: List of strategy names (e.g. ['dense', 'hybrid']). Default: ['dense', 'sparse', 'hybrid'].
        retrieve_fn_factory: Callable(config_name) -> retrieve_fn. If None, uses real RetrievalService.
        top_k: Retrieval top-k.

    Returns:
        Dict mapping config_name -> {
            'results': [EvaluationResult, ...],
            'aggregates': {mrr, recall_at_5, hit_at_5, precision_at_5, num_queries}
        }
    """
    path = Path(dataset_path)
    if not path.exists():
        raise FileNotFoundError(f"Dataset not found: {path}")
    with open(path, encoding="utf-8") as f:
        dataset = json.load(f)
    if not isinstance(dataset, list):
        raise ValueError("Dataset must be a JSON array")

    configs = configs or ["dense", "sparse", "hybrid"]
    out: dict[str, dict[str, Any]] = {}

    if retrieve_fn_factory is None:
        retrieve_fn_factory = _default_retrieve_factory()

    for config_name in configs:
        retrieve_fn = retrieve_fn_factory(config_name)
        results = evaluate_retrieval(dataset, retrieve_fn, top_k=top_k)
        aggregates = compute_aggregates(results)
        out[config_name] = {
            "results": [r.to_dict() for r in results],
            "aggregates": {k: round(v, 4) if isinstance(v, float) else v for k, v in aggregates.items()},
        }

    return out


def _default_retrieve_factory() -> Callable[[str], Callable[[str, int], list[dict[str, Any]]]]:
    """Build retrieve function factory using real RetrievalService from env."""

    def factory(config_name: str) -> Callable[[str, int], list[dict[str, Any]]]:
        from backend.rag_pipeline.config.model_store import store_config_for
        from backend.rag_pipeline.config.parameter_sets import DEFAULT_PARAM_SET_NAME, get_param_set
        from backend.rag_pipeline.core.retrieval import create_retrieval_service

        params = get_param_set(DEFAULT_PARAM_SET_NAME)
        model_name = params.embedding.model_name
        store = store_config_for(model_name)
        persist_dir = str(store.persist_directory)
        collection_name = store.collection_name
        ret = params.retrieval

        service = create_retrieval_service(
            strategy=config_name,
            model_name=model_name,
            persist_dir=persist_dir,
            collection_name=collection_name,
            hybrid_alpha=ret.hybrid_alpha,
            use_reranker=ret.use_reranker,
            reranker_model=ret.reranker_model,
            use_mmr=ret.use_mmr,
            mmr_lambda=ret.mmr_lambda,
            rerank_candidates=ret.rerank_candidates,
        )

        def retrieve(query: str, top_k: int) -> list[dict[str, Any]]:
            return service.retrieve(query=query, top_k=top_k, similarity_threshold=0.0)

        return retrieve

    return factory


def compare_embedding_models(
    dataset_path: str | Path,
    corpus: str | Path,
    models: list[str],
    configs: list[str] | None = None,
    top_k: int = 5,
) -> dict[str, dict[str, dict[str, Any]]]:
    """Evaluate the same corpus and benchmark with several embedding models.

    Each model indexes the files of ``corpus`` into its own temporary vector store, chunked as the default parameter
    set does, so the configured store is not touched.

    Args:
        dataset_path: Path to JSON benchmark file.
        corpus: Folder with the documents to index.
        models: Embedding model names.
        configs: Strategy names, as for :func:`run_evaluation`.
        top_k: Retrieval top-k.

    Returns:
        Dict mapping model name -> report of :func:`run_evaluation`.

    Raises:
        FileNotFoundError: The dataset or corpus does not exist, or the corpus holds no files.
    """
    if not Path(dataset_path).exists():
        raise FileNotFoundError(f"Dataset not found: {dataset_path}")
    files = sorted(f for f in Path(corpus).rglob("*") if f.is_file())
    if not files:
        raise FileNotFoundError(f"No documents found in corpus: {corpus}")

    reports = {}
    for model in models:
        # Chroma keeps its files open on Windows, so removing the folder is best effort.
        with tempfile.TemporaryDirectory(prefix="eval-index-", ignore_cleanup_errors=True) as folder:
            started = time.perf_counter()
            factory = _indexed_retrieve_factory(files, model, VectorStoreConfig(persist_directory=folder, collection_name="eval"))
            index_ms = (time.perf_counter() - started) * 1000
            query_ms: dict[str, list[float]] = {}
            report = run_evaluation(dataset_path, configs, _timed(factory, query_ms), top_k)
            for config_name, data in report.items():
                # Speed next to accuracy, so the cost of a faster model can be read off the same table.
                data["aggregates"]["index_ms"] = round(index_ms, 1)
                data["aggregates"]["mean_query_ms"] = round(statistics.fmean(query_ms.get(config_name) or [0.0]), 2)
            reports[model] = report
    return reports


def _timed(
    factory: Callable[[str], Callable[[str, int], list[dict[str, Any]]]], durations: dict[str, list[float]]
) -> Callable[[str], Callable[[str, int], list[dict[str, Any]]]]:
    """Wrap ``factory`` so every query of a config adds its duration in milliseconds to ``durations[config]``."""

    def timed_factory(config_name: str) -> Callable[[str, int], list[dict[str, Any]]]:
        retrieve = factory(config_name)

        def timed(query: str, top_k: int) -> list[dict[str, Any]]:
            started = time.perf_counter()
            try:
                return retrieve(query, top_k)
            finally:
                durations.setdefault(config_name, []).append((time.perf_counter() - started) * 1000)

        return timed

    return timed_factory


def _indexed_retrieve_factory(
    files: list[Path], model: str, config: VectorStoreConfig
) -> Callable[[str], Callable[[str, int], list[dict[str, Any]]]]:
    """Index ``files`` with ``model`` into the store of ``config`` and build retrieve functions over it."""
    from backend.ingestion.application.ingest_service import IngestionService
    from backend.ingestion.infrastructure.vector_store import get_vector_store_write
    from backend.rag_pipeline.config.parameter_sets import DEFAULT_PARAM_SET_NAME, get_param_set
    from backend.rag_pipeline.utils.embedding_model_utils import get_embedding_model

    params = get_param_set(DEFAULT_PARAM_SET_NAME)
    embedder = get_embedding_model(model)
    ingestion = IngestionService(embedding_provider=embedder, vector_store=get_vector_store_write(config))
    for file in files:
        ingestion.process_document_sync(
            file,
            embedding_model=model,
            chunk_size=params.chunking.chunk_size,
            chunk_overlap=params.chunking.chunk_overlap,
        )

    def factory(config_name: str) -> Callable[[str, int], list[dict[str, Any]]]:
        ret = params.retrieval
        service = create_retrieval_service(
            strategy=config_name,
            model_name=model,
            persist_dir=str(config.persist_directory),
            collection_name=config.collection_name,
            hybrid_alpha=ret.hybrid_alpha,
            use_reranker=ret.use_reranker,
            reranker_model=ret.reranker_model,
            use_mmr=ret.use_mmr,
            mmr_lambda=ret.mmr_lambda,
            rerank_candidates=ret.rerank_candidates,
            embedding_provider=embedder,
        )
        return lambda query, top_k: service.retrieve(query=query, top_k=top_k, similarity_threshold=0.0)

    return factory
