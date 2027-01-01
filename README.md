# 半導體良率 ETL 專案

本專案模擬晶圓廠 MES 良率資料流程：先由 FastAPI 提供量測資料 API，再以 ETL 管線抽取、計算良率、偵測異常，最後寫入分析用資料倉儲。

## 架構

資料流分成四段：

1. **FastAPI 模擬 MES API**  
   `server.py` 讀取 `fab_yield.db`，JOIN `yield_logs`、`lots`、`equipment` 三張表，提供 `GET /yields`。回傳格式為 `{"records": [...]}`，每筆包含 `log_id`、`lot_id`、`product`、`equipment_id`、`station`、`vendor`、`test_date`、`good_dies`、`bad_dies`、`defect_code`。

2. **requests 抽取**  
   `etl_pipeline.py` 的 `extract()` 以 requests 呼叫 `http://127.0.0.1:8000/yields`，取出 `records`。

3. **pandas 計算與異常偵測**  
   `transform()` 計算：
   - `total_dies = good_dies + bad_dies`
   - `yield_pct = good_dies / total_dies * 100`，四捨五入到小數第 2 位  
   接著篩出 `yield_pct < 95` 的異常紀錄，並依 `equipment_id`、`station`、`vendor` 彙總單筆平均良率 `avg_yield_pct`，由低到高排序。

4. **SQLAlchemy 寫入資料倉儲**  
   `load()` 以 SQLAlchemy 將結果寫入 `sqlite:///yield_warehouse.db` 的三張表：
   - `yield_clean`：完整計算後的良率紀錄
   - `yield_anomalies`：良率低於 95% 的異常紀錄
   - `equipment_summary`：各機台平均良率摘要

## 安裝

在本資料夾執行：

```bash
pip install -r requirements.txt
```

## 執行

請開兩個終端機，都先切到本資料夾。

**步驟 1：啟動 FastAPI 模擬 MES API**

```bash
python -m uvicorn server:app --reload
```

服務預設在 `http://127.0.0.1:8000`。可用瀏覽器開啟 `http://127.0.0.1:8000/yields` 確認資料。

**步驟 2：執行 ETL 管線**

```bash
python etl_pipeline.py
```

成功後會印出擷取筆數、異常筆數、各機台平均良率，並產生 `yield_warehouse.db`。

## 實際執行結果摘要

本次從 API 取得 **400** 筆量測紀錄。其中 **10** 筆 `yield_pct < 95`，且全部來自 **LITHO-03**。該機台單筆平均良率為 **94.57%**，是目前唯一低於 95% 的機台。

其餘有量測紀錄的機台平均良率皆高於 96%，由低到高為：

| equipment_id | station | vendor | avg_yield_pct |
| --- | --- | --- | ---: |
| LITHO-03 | Litho | Nikon | 94.57 |
| TEST-02 | Test | Teradyne | 96.75 |
| TEST-01 | Test | Teradyne | 96.80 |
| ETCH-02 | Etch | TEL | 96.86 |
| ETCH-01 | Etch | TEL | 96.94 |
| LITHO-02 | Litho | Nikon | 96.95 |
| LITHO-01 | Litho | Nikon | 97.10 |
| DEP-02 | Deposition | TEL | 97.13 |


## 第二階段：LLM 自動良率診斷報告

讀取 ETL 產出的 `yield_warehouse.db`，交給 Google Gemini 撰寫良率異常診斷報告，並以 FastAPI 提供給程式與人員使用。

### 檔案

- `llm_report.py`：單次執行版，在終端機印出原始資料與 AI 報告，方便人工核對。
- `report_api.py`：API 版，提供兩個網址：
  - `GET /report`：回傳 JSON（`model`、`report`），給其他程式或系統串接。
  - `GET /report/view`：回傳 HTML 網頁，給工程師直接閱讀。

### 設定 API 金鑰

1. 到 Google AI Studio 申請 Gemini API 金鑰。
2. 在本資料夾建立 `.env`，內容一行：

```text
GEMINI_API_KEY=你的金鑰
```

`.env` 已列在 `.gitignore`，不會上傳到 GitHub；程式以 `python-dotenv` 載入、`os.getenv()` 讀取，金鑰不寫死在程式碼中。

### 執行

```bash
python -m uvicorn report_api:app --reload
```

開啟 `http://127.0.0.1:8000/report/view` 查看報告。若 `server.py` 正在使用 8000 埠，可改用 `--port 8001`。

### 設計重點

- 數字由程式計算，文字由 AI 撰寫：實測發現 LLM 會把 PARTICLE 6 筆誤寫成 7 筆，且每次執行說法不同。因此改由 pandas 先算好缺陷筆數（`value_counts()`）與良率範圍，寫進提示詞，並規定 AI 只能引用這些數字。
- `temperature=0`：降低每次生成的隨機變化，讓報告較穩定。
- 輸出格式控制：提示詞要求純文字、不使用 Markdown 符號，避免終端機與網頁出現多餘符號。
- 人工核對：`llm_report.py` 會同時印出原始資料表，逐項比對 AI 報告中的機台、筆數與良率。

### 實測結果

修正後，報告正確指出 LITHO-03 平均良率 94.57%、10 筆異常全部來自此機台、缺陷為 PARTICLE 6 筆、OPEN 2 筆、SCRATCH 2 筆，異常良率範圍 82.51% 至 87.9%。

### 已知限制

- 「可能原因」為 LLM 依一般半導體知識推測，資料中並無根因欄位，需由製程工程師判斷。
- 每次開啟網頁都會呼叫一次 Gemini API，會消耗免費額度。
## 第三階段：報告快取與 AI 服務失敗備援

### 問題
每次打開 `/report` 或 `/report/view` 都會呼叫一次 Gemini，會帶來三個問題：
1. 成本：同一天資料沒變，重複呼叫只是浪費 API 額度。
2. 速度：每次都要等 AI 生成，使用者需要等好幾秒。
3. 可靠性：Gemini 服務一旦當機或網路中斷，整個報告頁面就會壞掉。

### 設計
- 每日快取：`yield_warehouse.db` 新增 `daily_reports` 表，以日期為主鍵，一天只存一份報告。請求進來時先查當天報告，有就直接回傳，不呼叫 AI。
- 失敗重試：呼叫 Gemini 失敗時自動重試，最多 3 次，每次間隔加倍（1 秒、2 秒），避免暫時性錯誤直接讓使用者看到失敗。
- 降級備援：3 次都失敗時，改回傳最近一份舊報告，並明確標示是哪一天的報告，不讓使用者誤以為是當天結果。

### 程式結構
- `get_daily_report()`：查快取、產生新報告並存檔、失敗時退回舊報告
- `generate_with_retry()`：重試邏輯
- `generate_report()`：實際呼叫 Gemini
- `build_prompt()`：從資料庫撈資料、組出提示詞

### 取捨
一天一份報告的好處是省成本、回應快、結果穩定；代價是當天資料若更新，報告不會即時反映。若需要即時性，可改為依資料更新時間讓快取失效。