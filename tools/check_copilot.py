"""Exercise fleet retrieval on synthetic records, optionally requiring actual CPU inference."""

import json
import os
from contextlib import closing

from lab.fleet.demo import demo


def evaluate():
    fleet = demo(19)
    with closing(fleet.db):
        job = dict(asset="P-019", job=fleet.jobs("P-019")[0]["id"])
        peer = "P" + str(job["job"])
        fleet.call(
            "inspect", dict(job, text="Synthetic bearing inspection", confirmed=True)
        )
        fleet.call("approve", dict(job, tech="maya"))
        fleet.call(
            "repair",
            dict(
                job, text="Completed bearing service in the training example.", cost=450
            ),
        )
        fleet.call("recover", job)
        if not fleet.call("verify", job)["verification"]["passed"]:
            raise RuntimeError("Peer repair never reached verified status")
        results = []
        model = os.getenv("FLEET_OLLAMA")
        for asset, question, expected in [
            ("P-001", "Explain this vibration trend", "T1"),
            ("P-001", "What evidence is there from similar repairs?", peer),
            ("M-005", "Why is the sensor flagged?", "M04"),
        ]:
            answer = fleet.call("ask", dict(asset=asset, question=question))
            notes = {r["id"]: r["text"] for r in answer["references"]}
            if (
                expected not in notes
                or (asset == "P-001" and "T1" not in notes)
                or (asset == "M-005" and (peer in notes or "T1" in notes))
            ):
                raise RuntimeError("Missing or unrelated evidence")
            inference = answer.get("inference")
            if model and (
                not inference
                or not inference["output_tokens"]
                or inference["reference"] not in notes
            ):
                raise RuntimeError("No verified local model response for " + question)
            results.append(
                dict(
                    asset=asset,
                    question=question,
                    expected=expected,
                    references=list(notes),
                    inference=inference,
                    matched_topic=None
                    if not inference
                    else inference["reference"] == expected,
                    excerpt=answer.get("unverified_local_summary"),
                )
            )
        return dict(
            scope="Synthetic fleet with evidence routing before model selection. Topic agreement does not assess diagnostic accuracy.",
            runs=results,
        )


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
