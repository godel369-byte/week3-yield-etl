from pathlib import Path

from fastapi import FastAPI
from sqlalchemy import create_engine, text

DB_PATH = Path(__file__).resolve().parent / "fab_yield.db"
engine = create_engine(f"sqlite:///{DB_PATH.as_posix()}")

app = FastAPI()

YIELDS_QUERY = text(
    """
    SELECT
        y.log_id,
        y.lot_id,
        l.product,
        y.equipment_id,
        e.station,
        e.vendor,
        y.test_date,
        y.good_dies,
        y.bad_dies,
        y.defect_code
    FROM yield_logs y
    JOIN lots l ON y.lot_id = l.lot_id
    JOIN equipment e ON y.equipment_id = e.equipment_id
    ORDER BY y.log_id
    """
)


@app.get("/yields")
def get_yields():
    with engine.connect() as conn:
        rows = conn.execute(YIELDS_QUERY).mappings().all()
    return {"records": [dict(row) for row in rows]}
