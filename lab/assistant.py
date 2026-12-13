"""Retrieve reviewed service notes and attach sample evidence without actuator access."""

import json
from functools import lru_cache

from sklearn.feature_extraction.text import TfidfVectorizer

from .data import ROOT, reasons


@lru_cache(maxsize=1)
def cards():
    chunks = (ROOT / "docs/service.md").read_text().split("\n## ")[1:]
    result = []
    for c in chunks:
        title, body = c.strip().split("\n", 1)
        key, title = title.split(" | ")
        result.append(dict(id=key, title=title, text=body.strip()))
    return result


def retrieve(query, packet):
    if not query.strip() or len(query) > 500:
        raise ValueError("Ask a question of 1–500 characters")
    raw = packet["raw"]
    i = len(raw["ms"]) - 1
    fault = reasons(raw["faults"][i])
    valid = bool(raw["valid"][i])
    est = packet["estimates"][-1] if packet["estimates"] else None
    label = (
        est["label"]
        if est
        and valid
        and not fault
        and raw["state"][i] == 1
        and i - est["idx"] < 50
        and all(raw["valid"][est["idx"] :])
        else None
    )
    corpus = cards()
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
    matrix = vec.fit_transform(
        [c["title"] + " " + c["title"] + " " + c["text"] for c in corpus]
    )
    context = " ".join(fault) or (label or "")
    scores = (vec.transform([query, context]) @ matrix.T).toarray()
    weights = scores[0] + (2 if fault else 0.5) * scores[1]
    found = [corpus[k] for k in weights.argsort()[::-1][:3] if weights[k] > 0.035]
    evidence = {
        "source": packet["source"],
        "ms": raw["ms"][i],
        "valid": valid,
        "faults": fault,
        "advisory": label,
        "rpm": raw["rpm"][i] if valid else None,
        "bus_a": raw["bus_a"][i] if valid else None,
    }
    prefix = "Latched trip. Keep the rig isolated. " if fault else "Advisory only. "
    return dict(
        evidence=evidence,
        references=found,
        answer=prefix
        + (
            " ".join("[" + x["id"] + "] " + x["text"] for x in found)
            or "Insufficient local evidence. Refer to the supervisor."
        ),
    )


def summarize(result, model):
    """Optional, user-selected loopback Ollama. No tools, prompts from CSV or redirects."""
    if not result["references"]:
        return result
    import http.client

    body = json.dumps(
        dict(
            model=model,
            stream=False,
            options=dict(temperature=0, num_predict=200),
            prompt="Write a short diagnostic evidence summary with [Mxx] citations only from these references. No actions, commands or instructions. State uncertainty. "
            + json.dumps(result),
        )
    )
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=60)
    try:
        conn.request(
            "POST", "/api/generate", body, {"Content-Type": "application/json"}
        )
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError("Local model unavailable")
        text = json.loads(response.read(65536))["response"]
        if not any("[" + r["id"] + "]" in text for r in result["references"]):
            raise ValueError("Uncited model response")
        return {**result, "unverified_local_summary": text}
    finally:
        conn.close()
