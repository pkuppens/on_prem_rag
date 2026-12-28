"""Compare local Ollama models for RAG answers and Dutch speech-to-text correction (#296).

A small smoke comparison, not a clinical validation: 10 benchmark questions with their gold passages, the same questions
with unrelated passages (the model should say it does not know), and 10 synthetic dictation sentences. All answers are
written to the report file so that they can be read by hand.

Usage:
    uv run python scripts/compare_llm_models.py medgemma2:e4b mistral --out tmp/analysis/models.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import time
from pathlib import Path

import litellm
import ollama

from backend.query_service.application.prompt_builder import PromptBuilder
from backend.stt.corrector import Corrector

BENCHMARK = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "healthcare_benchmark_clinical.json"

# (dictated with errors, terms that a correct correction holds). Synthetic; numbers must come through unchanged.
DICTATION = [
    ("de patient krijgt 500 milligram metformine twee maal daags", ["patiënt", "metformine"]),
    ("start met nitrofurantoine 100 milligram 2 keer per dag gedurende 5 dagen", ["nitrofurantoïne"]),
    ("bloeddruk 145 over 92, pols 88, temperatuur 38,4", ["bloeddruk"]),
    ("omeprazol 20 miligram eenmaal daags voor het ontbijt", ["omeprazol", "milligram"]),
    ("klachten van disurie en pollakisurie sinds 3 dagen", ["dysurie", "pollakisurie"]),
    ("geen koorts, geen flankpein, urine sediment afwijkend", ["flankpijn"]),
    ("paracetamol 1000 milligram maximaal 4 maal daags", ["paracetamol"]),
    ("verdenking pielonefritis, start ciprofloxacine 500 milligram", ["pyelonefritis", "ciprofloxacine"]),
    ("HbA1c 58 millimol per mol, eGFR 45", ["HbA1c", "eGFR"]),
    ("fosfomicine 3 gram eenmalig", ["fosfomycine"]),
]


def numbers(text: str) -> list[str]:
    return sorted(re.findall(r"\d+(?:[.,]\d+)?", text))


def gpu_used_mib() -> int | None:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return int(out.stdout.split()[0])


def unload(client: ollama.Client) -> None:
    for running in client.ps().models:
        client.generate(model=running.model, keep_alive=0)
    time.sleep(3)


def memory_and_speed(client: ollama.Client, model: str, context: int) -> dict:
    unload(client)
    before = gpu_used_mib()
    reply = client.generate(
        model=model, prompt="Leg in 150 woorden uit wat cystitis is.", options={"num_ctx": context, "temperature": 0}
    )
    after = gpu_used_mib()
    loaded = client.ps().models[0]
    return {
        "context": context,
        "gpu_mib_added": None if before is None else after - before,
        "share_on_gpu": round(loaded.size_vram / loaded.size, 2),
        "load_seconds": round(reply.load_duration / 1e9, 1),
        "tokens_per_second": round(reply.eval_count / (reply.eval_duration / 1e9), 1),
    }


def ask(model: str, prompt: str, extra: dict) -> tuple[str, float]:
    """A streamed answer through LiteLLM, the way the query service gets it, with its duration."""
    started = time.perf_counter()
    stream = litellm.completion(
        model=f"ollama/{model}",
        messages=[{"role": "user", "content": prompt}],
        stream=True,
        temperature=0,
        api_base=os.getenv("OLLAMA_HOST") or "http://localhost:11434",
        **extra,
    )
    answer = "".join(part.choices[0].delta.content or "" for part in stream)
    return answer.strip(), round(time.perf_counter() - started, 1)


def answers(model: str, extra: dict) -> list[dict]:
    """Each question with its own passages, then with the passages of an unrelated question."""
    os.environ["CHAT_PERSONA"] = "medical"
    builder = PromptBuilder(conversational=True)
    questions = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    rows = []
    for index, item in enumerate(questions):
        for grounded in (True, False):
            source = item if grounded else questions[(index + 6) % len(questions)]
            chunks = [{"document_name": "richtlijn", "text": text} for text in source["ground_truth_contexts"]]
            answer, seconds = ask(model, builder.build_qa_prompt(item["question"], chunks), extra)
            rows.append(
                {
                    "question": item["question"],
                    "expected": item["expected_answer"],
                    "grounded": grounded,
                    "answer": answer,
                    "seconds": seconds,
                }
            )
    return rows


def corrections(model: str) -> list[dict]:
    corrector = Corrector(model=model)
    rows = []
    for text, terms in DICTATION:
        started = time.perf_counter()
        result = corrector.correct(text)
        corrected = result.corrected_text
        rows.append(
            {
                "dictated": text,
                "corrected": corrected,
                "numbers_kept": numbers(corrected) == numbers(text),
                "terms_right": all(term.lower() in corrected.lower() for term in terms),
                "parsed": result.correction_confidence not in (0.0, 0.5),
                "seconds": round(time.perf_counter() - started, 1),
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("models", nargs="+", help="Ollama model names")
    parser.add_argument("--out", type=Path, default=Path("tmp/analysis/models.json"))
    parser.add_argument("--no-think", action="store_true", help="switch off thinking for the generated answers")
    args = parser.parse_args()
    extra = {"think": False} if args.no_think else {}

    client = ollama.Client()
    report = {}
    for model in args.models:
        report[model] = {
            "resources": [memory_and_speed(client, model, context) for context in (4096, 8192)],
            "answers": answers(model, extra),
            "corrections": corrections(model),
        }
        result = report[model]
        print(model, json.dumps(result["resources"]))
        print("  median answer seconds", statistics.median(r["seconds"] for r in result["answers"]))
        print("  <think> in answers", sum("<think" in r["answer"] or "<|" in r["answer"] for r in result["answers"]))
        for key in ("numbers_kept", "terms_right", "parsed"):
            print(f"  dictation {key}: {sum(r[key] for r in result['corrections'])}/{len(DICTATION)}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
