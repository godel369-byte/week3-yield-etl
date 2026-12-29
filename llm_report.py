# 匯入 os，用來讀取環境變數
import os
# 匯入 sqlite3，用來連 SQLite 資料庫
import sqlite3
# 匯入 pandas，用來把查詢結果變成表格
import pandas as pd
# 從 python-dotenv 匯入 load_dotenv，把 .env 載進來
from dotenv import load_dotenv
# 從 Google 的套件匯入 genai，這是呼叫 Gemini 的工具箱
from google import genai

# 讀取 .env 檔案
load_dotenv()
# 從環境變數取出 Gemini 的 API 金鑰
API_KEY = os.getenv("GEMINI_API_KEY")
# 建立 Gemini 客戶端物件，帶著金鑰，之後都透過它跟 AI 講話
client = genai.Client(api_key=API_KEY)

# 連到模組 3 做好的分析資料庫
conn = sqlite3.connect("yield_warehouse.db")
# 撈出機台良率彙總表
summary = pd.read_sql("SELECT * FROM equipment_summary", conn)
# 撈出良率低於 95% 的異常紀錄
anomalies = pd.read_sql("SELECT * FROM yield_anomalies", conn)
# 撈完就關閉資料庫連線
conn.close()

# 印出機台彙總表，讓人可以核對 AI 講的數字
print(summary)
# 印出異常紀錄表，確認 AI 引用的欄位真的存在
print(anomalies)

# 組出要問 AI 的提示詞，用 f 字串把兩張表塞進文字裡
prompt = f"""你是半導體廠的良率工程師。
以下是各機台的良率彙總：
{summary.to_string(index=False)}

以下是良率低於 95% 的異常紀錄：
{anomalies.to_string(index=False)}

請用繁體中文寫一份 300 字以內的診斷報告：
1. 哪台機台最可疑，根據哪些數字
2. 可能的原因
3. 建議工程師先檢查什麼
請用純文字輸出，不要使用任何 Markdown 符號（例如 ** 或 #）。
"""

# 把提示詞送給 Gemini 模型，等它回答
response = client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt)
# 印出 AI 回答的文字
print(response.text)