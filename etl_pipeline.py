"""Extract yield records from the FastAPI service, transform them, and load SQLite."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import requests
from sqlalchemy import create_engine

BASE_DIR = Path(__file__).resolve().parent
API_URL = "http://127.0.0.1:8000/yields"
WAREHOUSE_PATH = BASE_DIR / "yield_warehouse.db"
WAREHOUSE_URL = f"sqlite:///{WAREHOUSE_PATH.as_posix()}"
ANOMALY_THRESHOLD = 95.0


def extract() -> pd.DataFrame:
    response = requests.get(API_URL, timeout=30)
    response.raise_for_status()
    payload = response.json()
    records = payload.get("records", [])
    return pd.DataFrame(records)


def transform(raw_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    clean_df = raw_df.copy()
    clean_df["total_dies"] = clean_df["good_dies"] + clean_df["bad_dies"]
    clean_df["yield_pct"] = (
        clean_df["good_dies"] / clean_df["total_dies"] * 100
    ).round(2)

    anomalies_df = clean_df.loc[clean_df["yield_pct"] < ANOMALY_THRESHOLD].copy()

    equipment_summary = (
        clean_df.groupby(["equipment_id", "station", "vendor"], as_index=False)
        .agg(
            record_count=("log_id", "count"),
            avg_yield_pct=("yield_pct", "mean"),
        )
        .sort_values("avg_yield_pct", ascending=True)
        .reset_index(drop=True)
    )
    equipment_summary["avg_yield_pct"] = equipment_summary["avg_yield_pct"].round(2)

    return clean_df, anomalies_df, equipment_summary


def load(
    clean_df: pd.DataFrame,
    anomalies_df: pd.DataFrame,
    equipment_summary: pd.DataFrame,
) -> None:
    engine = create_engine(WAREHOUSE_URL)
    clean_df.to_sql("yield_clean", engine, if_exists="replace", index=False)
    anomalies_df.to_sql("yield_anomalies", engine, if_exists="replace", index=False)
    equipment_summary.to_sql(
        "equipment_summary", engine, if_exists="replace", index=False
    )


def print_summary(
    raw_df: pd.DataFrame,
    clean_df: pd.DataFrame,
    anomalies_df: pd.DataFrame,
    equipment_summary: pd.DataFrame,
) -> None:
    print(f"擷取筆數: {len(raw_df)}")
    print(f"yield_clean 筆數: {len(clean_df)}")
    print(f"yield_anomalies 筆數: {len(anomalies_df)} (yield_pct < {ANOMALY_THRESHOLD})")
    print(f"equipment_summary 機台數: {len(equipment_summary)}")
    print("機台平均良率（由低到高）:")
    for row in equipment_summary.itertuples(index=False):
        print(
            f"  {row.equipment_id} / {row.station} / {row.vendor}: "
            f"{row.avg_yield_pct:.2f}% ({row.record_count} 筆)"
        )
    print(f"資料已寫入: {WAREHOUSE_PATH.name}")


def main() -> None:
    raw_df = extract()
    clean_df, anomalies_df, equipment_summary = transform(raw_df)
    load(clean_df, anomalies_df, equipment_summary)
    print_summary(raw_df, clean_df, anomalies_df, equipment_summary)


if __name__ == "__main__":
    main()
