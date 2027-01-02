import os
import sqlite3
import time
from datetime import date, datetime
import pandas as pd
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai import errors
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

load_dotenv()
API_KEY = os.getenv("GEMINI_API_KEY")
MODEL_NAME = "gemini-3.5-flash-lite"
RETRY_CODES = (429, 500, 503, 504)
client = genai.Client(api_key=API_KEY)
app = FastAPI()

conn = sqlite3.connect("yield_warehouse.db")
conn.execute("CREATE TABLE IF NOT EXISTS daily_reports (report_date TEXT PRIMARY KEY, report TEXT)")
conn.commit()
conn.close()


@app.get("/report")
def get_report():
    result = get_daily_report()
    table = None
    if result["table"] is not None:
        table = result["table"].to_dict(orient="records")
    return {"model": MODEL_NAME, "status": result["status"], "report": result["report"], "table": table}


@app.get("/report/view", response_class=HTMLResponse)
def view_report():
    result = get_daily_report()
    report_html = result["report"].replace("\n", "<br>")
    table_html = ""
    if result["table"] is not None:
        table_html = result["table"].to_html(index=False)
    return f"""<html>
<head><meta charset="utf-8"><title>良率異常診斷報告</title></head>
<body style="font-family: sans-serif; max-width: 800px; margin: 40px auto; line-height: 1.8;">
<h1>半導體良率異常診斷報告</h1>
<p>模型：{MODEL_NAME}</p>
<p>{report_html}</p>
{table_html}
</body>
</html>"""


def get_daily_report():
    today = date.today().isoformat()
    conn = sqlite3.connect("yield_warehouse.db")
    row = conn.execute("SELECT report FROM daily_reports WHERE report_date = ?", (today,)).fetchone()
    conn.close()
    if row is not None:
        return {"status": "成功", "report": row[0], "table": None}
    report = generate_with_retry()
    if report is not None:
        conn = sqlite3.connect("yield_warehouse.db")
        conn.execute("INSERT INTO daily_reports VALUES (?, ?)", (today, report))
        conn.commit()
        conn.close()
        return {"status": "成功", "report": report, "table": None}
    summary, anomalies = load_data()
    message = f"今日 AI 診斷產生失敗，已通知負責工程師。以下是程式直接從資料庫算出的今日各機台良率，另有 {len(anomalies)} 筆良率低於 95% 的異常紀錄。"
    return {"status": "失敗", "report": message, "table": summary}


def generate_with_retry():
    wait = 1
    for attempt in range(1, 4):
        try:
            return generate_report()
        except errors.APIError as error:
            print(f"第 {attempt} 次呼叫 Gemini 失敗：{error}")
            if error.code not in RETRY_CODES:
                notify_engineer(f"Gemini 錯誤 {error.code}，重試也不會好，已停止：{error}")
                return None
        except Exception as error:
            print(f"第 {attempt} 次呼叫 Gemini 失敗：{error}")
        if attempt < 3:
            time.sleep(wait)
            wait = wait * 2
    notify_engineer("Gemini 連續 3 次呼叫失敗，今日 AI 報告沒有產生")
    return None


def notify_engineer(message):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open("alerts.log", "a", encoding="utf-8") as file:
        file.write(f"{now} {message}\n")
    print(f"已通知負責工程師：{message}")


def generate_report():
    print("正在呼叫 Gemini...")
    prompt = build_prompt()
    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0),
    )
    return response.text


def build_prompt():
    summary, anomalies = load_data()
    defect_counts = anomalies["defect_code"].value_counts()
    min_yield = anomalies["yield_pct"].min()
    max_yield = anomalies["yield_pct"].max()
    prompt = f"""你是半導體廠的良率工程師。
以下是各機台的良率彙總：
{summary.to_string(index=False)}

以下是良率低於 95% 的異常紀錄：
{anomalies.to_string(index=False)}

以下數字已由程式精確計算，報告中提到這些數字時只能使用這裡的值，不可以自己重新計算或估計：
異常紀錄總筆數：{len(anomalies)}
各缺陷代碼筆數：
{defect_counts.to_string()}
異常紀錄良率範圍：{min_yield}% 至 {max_yield}%

請用繁體中文寫一份 300 字以內的診斷報告：
1. 哪台機台最可疑，根據哪些數字
2. 可能的原因
3. 建議工程師先檢查什麼
請用純文字輸出，不要使用任何 Markdown 符號（例如 ** 或 #）。
"""
    return prompt


def load_data():
    conn = sqlite3.connect("yield_warehouse.db")
    summary = pd.read_sql("SELECT * FROM equipment_summary", conn)
    anomalies = pd.read_sql("SELECT * FROM yield_anomalies", conn)
    conn.close()
    return summary, anomalies