"""Private stateless simulation worker. No equipment drivers or fleet credentials."""

from threading import BoundedSemaphore
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict

from lab.neuro.study import study

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
slots = BoundedSemaphore(2)


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    mask: int = 16
    start: int = 480
    duration: int = 300
    inflow: float = 9.4
    policy: int = 0
    spread: float = 0.1
    pv: float = 8
    capacity: float = 16
    dc: Literal["healthy", "winding", "drag"] = "drag"
    seed: int = 0
    repair: float = 15000
    replacement: float = 82000
    loss_hour: float = 7200


@app.get("/health")
def health():
    return {"scope": "simulation"}


@app.post("/study")
def forecast(inputs: Inputs):
    if not slots.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Worker busy")
    try:
        result = study(**inputs.model_dump())
        result.pop("frames")
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    finally:
        slots.release()
