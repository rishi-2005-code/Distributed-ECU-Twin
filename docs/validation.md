# What the experiments establish

## Local language models

I/O path for `ask` with a local model enabled

1. Compute the status and advisory from the selected run. Retrieve up to three reviewed service notes. A latched trip restricts the notes to the associated faults. Explicit remaining-life questions route to M10 when there is no trip.
2. Pass the question, measurement summary and candidate sentences to a locally installed model on loopback. Require an excerpt key using [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs). Arbitrary text and unknown keys fail validation.
3. Display the selected sentence with its citation, or withhold a conflicting choice. Keep the full references and original evidence available. The assistant has no control path to the ECU.

| Recorded local run | Expected note selected | Multiple notes available | Withheld |
|---|---:|---:|---:|
| [Qwen2.5 0.5B](../reports/ollama.json) | 9/9 | 4/9 | 0 |
| [Qwen2.5 1.5B](../reports/ollama15.json) | 7/9 | 4/9 | 2 |

Each row used actual CPU inference with Ollama 0.40.22 and simulated ECU telemetry. The logs include prompts' questions, response keys, model digests, displayed excerpts, token counts and timing. Five cases offered one note each. The other four had multiple notes. This is a small regression test of the combined retrieval, routing and generation pipeline. The expected IDs test the topic only. The smaller model picked the correct drag note but its first sentence alone does not explain the current rise. There is no evidence of independent diagnostic accuracy or general superiority. An initial confusion between vibration thresholds and lifetime motivated the explicit M10 rule. Keep a qualified person in the loop.

Reproduce with Ollama installed locally and cloud features disabled in the serving process. Use installed local weights only. The application never pulls models. The explicit pull commands below require internet and disk space. Use synthetic data when testing. The CLI sends the question and numerical summary to the local server.

```bash
make build/sim
# Terminal 1, with any previous Ollama process stopped
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve

# Terminal 2
ollama pull qwen2.5:0.5b
ollama pull qwen2.5:1.5b
python -m lab llm-check --ollama qwen2.5:0.5b
python -m lab llm-check --ollama qwen2.5:1.5b
python -m lab ask "Why did telemetry stop?" --case dropout --ollama qwen2.5:0.5b
```

Model tags can change. Compare digests before comparing results. Ordinary CI uses doubles for error paths so the dashboard and tests work offline.
