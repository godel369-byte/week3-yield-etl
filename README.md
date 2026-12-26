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
