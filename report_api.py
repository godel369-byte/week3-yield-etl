# 匯入 os，用來讀取環境變數
import os
# 匯入 sqlite3，用來連 SQLite 資料庫
import sqlite3
# 匯入 pandas，用來把查詢結果變成表格
import pandas as pd
# 從 python-dotenv 匯入 load_dotenv，把 .env 載進來
from dotenv import load_dotenv
# 從 Google 的套件匯入 genai，呼叫 Gemini 用
from google import genai
# 新增：從 genai 匯入 types，用來設定生成參數（例如 temperature）
from google.genai import types
# 從 fastapi 匯入 FastAPI 類別，用來建立 API 伺服器
from fastapi import FastAPI
# 從 fastapi 匯入 HTMLResponse，用來回傳網頁而不是 JSON
from fastapi.responses import HTMLResponse

# 讀取 .env 檔案
load_dotenv()
# 從環境變數取出 Gemini 的 API 金鑰
API_KEY = os.getenv("GEMINI_API_KEY")
# 設定要用的模型名稱
MODEL_NAME = "gemini-3.5-flash-lite"
# 建立 Gemini 客戶端物件
client = genai.Client(api_key=API_KEY)
# 建立 FastAPI 伺服器物件
app = FastAPI()


# 定義函式：從資料庫撈最新資料，組成要問 AI 的提示詞
def build_prompt():
    # 連到分析資料庫
    conn = sqlite3.connect("yield_warehouse.db")
    # 撈出機台良率彙總表
    summary = pd.read_sql("SELECT * FROM equipment_summary", conn)
    # 撈出良率低於 95% 的異常紀錄
    anomalies = pd.read_sql("SELECT * FROM yield_anomalies", conn)
    # 關閉資料庫連線
    conn.close()
    # 新增：用 pandas 算出每種缺陷代碼各有幾筆（程式算，保證正確）
    defect_counts = anomalies["defect_code"].value_counts()
    # 新增：算出異常紀錄的最低與最高良率
    min_yield = anomalies["yield_pct"].min()
    # 新增：最高良率
    max_yield = anomalies["yield_pct"].max()
    # 組出提示詞，把表格和程式算好的數字都塞進去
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
    # 把組好的提示詞交回去
    return prompt


# 定義函式：組提示詞、問 Gemini、交回報告文字（兩個網址共用）
def generate_report():
    # 拿到最新的提示詞
    prompt = build_prompt()
    # 新增 config：temperature=0 讓 AI 每次盡量挑最穩定的說法，減少隨機變化
    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0),
    )
    # 把 AI 寫的報告文字交回去
    return response.text


# 給程式讀的網址：回傳 JSON
@app.get("/report")
# 定義處理 /report 的函式
def get_report():
    # 包成字典回傳，FastAPI 會自動轉成 JSON
    return {"model": MODEL_NAME, "report": generate_report()}


# 給人看的網址：回傳網頁
@app.get("/report/view", response_class=HTMLResponse)
# 定義處理 /report/view 的函式
def view_report():
    # 拿到報告，並把換行符號 \n 換成網頁的換行標籤 <br>
    report_html = generate_report().replace("\n", "<br>")
    # 組出一個簡單的網頁並回傳
    return f"""<html>
<head><meta charset="utf-8"><title>良率異常診斷報告</title></head>
<body style="font-family: sans-serif; max-width: 800px; margin: 40px auto; line-height: 1.8;">
<h1>半導體良率異常診斷報告</h1>
<p>模型：{MODEL_NAME}</p>
<p>{report_html}</p>
</body>
</html>"""