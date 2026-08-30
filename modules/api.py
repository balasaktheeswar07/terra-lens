"""FastAPI REST API for LRMS/DILRMP integration."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterator
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .database import (
    get_all_records,
    get_audit_log,
    get_dashboard_stats,
    get_record,
    get_records,
    init_db,
    log_audit,
    update_record_status,
)

app = FastAPI(title="Terra Lens REST API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class StatusUpdate(BaseModel):
    status: str = Field(pattern="^(pending|verified|rejected)$")
    verified_by: str | None = None
    notes: str | None = None


@app.on_event("startup")
def startup() -> None:
    init_db()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/stats")
def stats() -> dict[str, int]:
    return get_dashboard_stats()


@app.get("/api/v1/records")
def records(status: str | None = Query(default=None), district: str | None = Query(default=None)) -> list[dict[str, Any]]:
    return get_records(status=status, district=district)


@app.get("/api/v1/records/{record_id}")
def record(record_id: int) -> dict[str, Any]:
    result = get_record(record_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Record not found")
    return result


@app.put("/api/v1/records/{record_id}/status")
def update_status(record_id: int, payload: StatusUpdate) -> dict[str, Any]:
    result = update_record_status(record_id, payload.status, payload.verified_by, payload.notes)
    if result is None:
        raise HTTPException(status_code=404, detail="Record not found")
    log_audit(record_id, "status_update", json.dumps(payload.model_dump()), payload.verified_by)
    return result


def _json_rows() -> Iterator[str]:
    yield "["
    first = True
    for item in get_all_records(limit=5000):
        if not first:
            yield ","
        yield json.dumps(item, default=str)
        first = False
    yield "]"


def _csv_rows() -> Iterator[str]:
    rows = get_all_records(limit=5000)
    if not rows:
        return
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()), extrasaction="ignore")
    writer.writeheader()
    yield output.getvalue()
    for item in rows:
        output.seek(0)
        output.truncate(0)
        writer.writerow(item)
        yield output.getvalue()


@app.get("/api/v1/export/json")
def export_json() -> StreamingResponse:
    return StreamingResponse(
        _json_rows(), media_type="application/json", headers={"Content-Disposition": "attachment; filename=terra-lens-records.json"}
    )


@app.get("/api/v1/export/csv")
def export_csv() -> StreamingResponse:
    return StreamingResponse(
        _csv_rows(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=terra-lens-records.csv"}
    )


@app.get("/api/v1/audit")
def audit() -> list[dict[str, Any]]:
    return get_audit_log(limit=200)
