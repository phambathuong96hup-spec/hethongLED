from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List
import aiosqlite
import json
import datetime

app = FastAPI()

DB_PATH = "../storage.db"  # Relative to backend directory

class DrugItem(BaseModel):
    sku: str
    qty: int

class ScanPayload(BaseModel):
    prescription_id: str
    drugs: List[DrugItem]

class TriggerPayload(BaseModel):
    location_ids: List[int]

@app.on_event("startup")
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("SELECT 1 FROM drugs LIMIT 1")
        # If tables do not exist, let migration script handle it beforehand

@app.post("/api/scan")
async def scan(payload: ScanPayload):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT location_id FROM drugs WHERE sku = ?",
            (payload.drugs[0].sku,)
        )
        rows = await cursor.fetchall()
        if not rows:
            raise HTTPException(status_code=404, detail="SKU not found")
        location_ids = [r[0] for r in rows]
        # Log the scan
        await db.execute(
            "INSERT INTO scan_log (timestamp, prescription_id, drug_skus, location_ids) VALUES (?, ?, ?, ?)",
            (
                datetime.datetime.utcnow().isoformat(),
                payload.prescription_id,
                json.dumps([d.sku for d in payload.drugs]),
                json.dumps(location_ids),
            ),
        )
        await db.commit()
    return {"location_ids": location_ids}

@app.post("/api/trigger")
async def trigger(payload: TriggerPayload):
    # Forward to ESP32 HTTP endpoint (hardcoded IP for now)
    import httpx
    esp_ip = "192.168.1.50"  # TODO: configure
    ids_param = ",".join(map(str, payload.location_ids))
    try:
        r = await httpx.AsyncClient().get(f"http://{esp_ip}/set?ids={ids_param}")
        r.raise_for_status()
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))
    return {"status": "sent"}

@app.get("/api/logs")
async def get_logs():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("SELECT * FROM scan_log ORDER BY id DESC LIMIT 100")
        rows = await cursor.fetchall()
        cols = [description[0] for description in cursor.description]
        logs = [dict(zip(cols, row)) for row in rows]
    return logs
