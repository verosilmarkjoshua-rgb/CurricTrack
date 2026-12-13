import json
from datetime import datetime, timezone
from pathlib import Path
from models.database import get_db
from .stages import AcquireStage, ValidateStage, CleanStage, ProcessStage, StoreStage, ServeStage

BASE = Path(__file__).resolve().parents[1]

def run_pipeline(source=None):
    db = get_db()
    source = source or BASE / "data" / "raw" / "grade_history.csv"
    started = datetime.now(timezone.utc).isoformat()
    cur = db.execute("INSERT INTO pipeline_runs(started_at,status) VALUES(?,?)", (started, "running"))
    run_id = cur.lastrowid; db.commit()
    stages = [AcquireStage(source), ValidateStage(), CleanStage(), ProcessStage(), StoreStage(db), ServeStage()]
    data, overall = None, "done"
    for stage in stages:
        before = len(data) if isinstance(data, list) else (len(data.get("valid", [])) if isinstance(data, dict) and "valid" in data else (len(data.get("records", [])) if isinstance(data, dict) and "records" in data else 0))
        try:
            data, elapsed = stage.run(data)
            after = len(data) if isinstance(data, list) else (len(data.get("valid", [])) if isinstance(data, dict) and "valid" in data else (data.get("inserted", len(data.get("records", []))) if isinstance(data, dict) and "inserted" in data else (len(data.get("records", [])) if isinstance(data, dict) and "records" in data else data.get("imported", 0))))
            message = json.dumps({"rejected": len(data.get("rejected", []))}) if isinstance(data, dict) else ""
            db.execute("INSERT INTO pipeline_stage_logs(run_id,stage,status,records_in,records_out,duration_ms,message) VALUES(?,?,?,?,?,?,?)",
                       (run_id, stage.name, "done", before, after, elapsed, message))
            db.commit()
        except Exception as exc:
            overall = "failed"
            db.execute("INSERT INTO pipeline_stage_logs(run_id,stage,status,records_in,records_out,duration_ms,message) VALUES(?,?,?,?,?,?,?)",
                       (run_id, stage.name, "failed", before, 0, 0, str(exc)))
            db.commit()
            break
    db.execute("UPDATE pipeline_runs SET finished_at=?,status=?,message=? WHERE id=?",
               (datetime.now(timezone.utc).isoformat(), overall, "Pipeline completed" if overall == "done" else "Pipeline stopped; inspect stage logs", run_id))
    db.commit()
    return {"run_id": run_id, "status": overall, "result": data}
