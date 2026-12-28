# MedGemma 2 E4B: evaluation for RAG answers and Dutch speech-to-text correction (#296)

Created: 2026-12-28

## Outcome

| Use case | Decision | Why |
|---|---|---|
| RAG answers | **Not adopted as default.** Usable as an opt-in model, with thinking off | Answers Dutch questions in Dutch and says when it does not know; answer quality is still unmeasured |
| Dutch STT correction | **Rejected for now** | Barely better than `mistral` on terms and changed a unit: `58 millimol per mol` became `58 mmol/L` |
| Agent tasks | Not evaluated | The medical agents were removed (#342) |
| 26B, audio, scanned lab reports | Not evaluated | Outside the owner's scope of 2026-12-05 |

## Setup

RTX 4090 (24 GB), Ollama, `medgemma2:e4b` against `mistral` (the default) and `llama3.2`, temperature 0.
Reproduce with:

```bash
uv run python scripts/compare_llm_models.py medgemma2:e4b mistral llama3.2
uv run python scripts/compare_llm_models.py medgemma2:e4b --no-think
```

## Memory and speed

| Model | GPU memory at 4K / 8K context | Tokens/s | Median answer | Correction per sentence |
|---|---|---|---|---|
| `medgemma2:e4b`, thinking (default) | 5.1 / 5.0 GB | 159 | 3.8 s | 6.6 s |
| `medgemma2:e4b`, thinking off | 5.0 GB (8K) | 158 | 0.5 s | 1.1 s |
| `mistral` | 5.1 / 5.7 GB | 174 | 0.3 s | 0.6 s |
| `llama3.2` | 2.8 / 3.3 GB | 300 | 0.3 s | 0.8 s |

All ran fully on the GPU. **Not measured:** the 8 GB laptop GPU, and memory together with the embedding model and
faster-whisper.

## Thinking

`medgemma2` thinks by default in Ollama. Nothing leaked into answers, but it costs time, and the corrector's budget of
1024 tokens was often used up before any answer: only 4 of 10 corrections could be parsed, the rest silently kept the
dictated text. The corrector now passes `think=False`. Generated answers still think (https://github.com/pkuppens/on_prem_rag/issues/419).

## Answers

10 questions of the clinical benchmark, each with its own passages and with another question's passages, medical persona.

**The benchmark cannot measure answer quality:** only 2 of 10 expected answers occur in the question's own passages
(https://github.com/pkuppens/on_prem_rag/issues/418). "I do not know" is therefore often the right answer. Read by hand:

- `medgemma2:e4b` answered in Dutch and declined where the passages lacked the answer.
- `mistral` answered Dutch questions in English, although the prompt asks for the language of the question.
- `llama3.2` often refused with a generic "I cannot give medical advice", also where declining was not needed. This
  matters for `CHAT_PERSONA=medical`.

## Speech-to-text correction

10 synthetic dictation sentences through `Corrector`.

| Model | Numbers unchanged | Expected terms right |
|---|---|---|
| `medgemma2:e4b`, thinking off | 10/10 | 5/10 |
| `mistral` | 10/10 | 4/10 |
| `llama3.2` | 10/10 | 6/10 |

The numbers check does not catch changed units; the unit error above was found by reading. Ten sentences are too few to
rank these models.

## License

MedGemma 2 is under Google's [HAI-DEF terms](https://developers.google.com/health-ai-developer-foundations/terms) and
prohibited use policy. It is not open source, and its output is not meant to inform diagnosis or treatment without
validation. Google states that Dutch is untested.
