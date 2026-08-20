# SQL Agent API 文件

給前端 / APP 串接用。

- **Base URL**：`http://127.0.0.1:8001`（跑在別台機器就換成該機器的 IP）
- **互動式文件**：<http://127.0.0.1:8001/docs>　←　可以直接在瀏覽器上測試
- **Content-Type**：`application/json`
- **編碼**：UTF-8
- **認證**：`X-API-Key` header，見第 1-1 節

---

# 1. 啟動服務

```bash
cd NPU-CSIE-SQL-Agent
conda activate sql-agent
python init_db.py            # 第一次才需要，建立資料庫
python -m uvicorn api:app --port 8001
```

要讓區網內其他電腦連得到，加上 `--host 0.0.0.0`：

```bash
python -m uvicorn api:app --host 0.0.0.0 --port 8001
```

---

# 1-1. API Key

## 怎麼帶

每次呼叫 `/sql/query`，在 Header 帶上我給你的 Key：

```http
X-API-Key: sk-npu-sql-xxxxxxxxxxxxxxxx
```

習慣用 Bearer 的話也可以，兩種擇一就好：

```http
Authorization: Bearer sk-npu-sql-xxxxxxxxxxxxxxxx
```

Key 不會出現在這份文件裡，我另外私訊給你。

## 要怎麼知道現在需不需要帶

打 `GET /health`，看 `auth_required`：

```json
{ "status": "ok", "service": "sql-agent", "auth_required": true }
```

`false` 的時候（例如我在自己電腦上跑）不帶也能通，但**程式裡固定帶著就對了**，
之後我把服務開到區網上你不用改任何東西。

## 沒帶或帶錯

```text
HTTP 401
{ "detail": "API Key 不正確。" }
```

## 這把 Key 不能取代 student_id

```text
API Key    →  你是不是我們的 APP？
student_id →  你是哪一個學生？
```

**兩個都要傳。** 只帶 Key 不帶 `student_id`，等於任何人都能查任何人的成績。

## 在 /docs 上測

<http://127.0.0.1:8001/docs> 右上角有 **Authorize** 按鈕，
填一次之後底下每一支都會自動帶。

---

# 2. Endpoint 一覽

| Method | 路徑 | 用途 | 要 API Key |
|---|---|---|---|
| `GET` | `/` | 服務資訊 | 否 |
| `GET` | `/health` | 健康檢查 | 否 |
| `GET` | `/intents` | 支援的查詢意圖清單 | 是 |
| `POST` | `/sql/query` | **主要 API：自然語言查詢** | 是 |

---

# 3. POST /sql/query

## 3-1. Request

```json
{
  "query": "我修了多少學分？",
  "student_id": "C110001",
  "use_llm": true,
  "max_rows": 100
}
```

| 欄位 | 型別 | 必填 | 預設 | 說明 |
|---|---|---|---|---|
| `query` | string | **是** | — | 使用者的自然語言問題 |
| `student_id` | string \| null | 否 | `null` | **登入學生的學號**，強烈建議傳入 |
| `use_llm` | boolean | 否 | `true` | 規則模板沒命中時，是否允許 LLM 生成 SQL |
| `max_rows` | integer | 否 | `100` | 最多回傳幾筆（範圍 1～200） |

## 3-2. student_id 很重要

**請一定要傳登入者的學號。**

這個欄位決定「查誰的資料」，而且它的優先序**高於**問題文字裡出現的學號。

```
情況 A：有傳 student_id
  傳入 C110001，使用者問「C110004 修了多少學分？」
  → 系統回傳 C110001 自己的資料
  → warning = "cannot_query_other_student"
  → summary 開頭會說明「你只能查詢自己的資料」

情況 B：沒傳 student_id
  → 改用問題文字裡的學號
  → 文字裡也沒有 → warning = "missing_student_id"
```

**這是資料隔離的關鍵。** 如果 APP 不傳 `student_id`，任何人都能查任何人的成績。

## 3-3. Response

HTTP 200，格式固定：

```json
{
  "success": true,
  "data": {
    "query": "我修了多少學分？",
    "intent": "credits_summary",
    "mode": "template",
    "student_id": "C110001",
    "extracted_params": { "student_id": "C110001" },
    "sql": "SELECT SUM(c.credits) AS earned_credits, COUNT(*) AS passed_course_count FROM enrollments AS e JOIN courses AS c ON e.course_code = c.course_code WHERE e.student_id = ? AND e.status = '通過' LIMIT 1",
    "sql_params": ["C110001"],
    "columns": ["earned_credits", "passed_course_count"],
    "row_count": 1,
    "results": [
      { "earned_credits": 83, "passed_course_count": 35 }
    ],
    "summary": "目前已通過 35 門課，累計取得 83 學分。",
    "warning": null
  }
}
```

### data 各欄位

| 欄位 | 型別 | 說明 |
|---|---|---|
| `query` | string | 原始問題（原樣回傳） |
| `intent` | string | 判斷出的查詢意圖，見第 4 節。判斷不出來是 `"unknown"` |
| `mode` | string | `"template"`＝規則模板／`"llm"`＝LLM 生成／`"none"`＝沒產生 SQL |
| `student_id` | string \| null | 實際查詢的學號 |
| `extracted_params` | object | 從問題抽出的條件 |
| `sql` | string \| null | 實際執行的 SQL（Debug 用，正式畫面不用顯示） |
| `sql_params` | array | 參數化查詢帶入的值 |
| `columns` | array\<string\> | `results` 的欄位名稱與順序 |
| `row_count` | integer | 實際回傳筆數 |
| `results` | array\<object\> | **原始資料列**，要自己排版就用這個 |
| `summary` | string | **中文摘要**，要直接顯示就用這個 |
| `warning` | string \| null | 有狀況時的代碼，見第 5 節 |

## 3-4. 前端該用哪個欄位？

```
想直接顯示一句話         →  summary
想自己做表格 / 圖表      →  results ＋ columns
想做 Debug 面板          →  intent / mode / sql
判斷有沒有問題           →  warning
```

**最簡單的做法：顯示 `summary` 就好。** 它已經是完整的中文句子。

---

# 4. 支援的查詢意圖

`GET /intents` 可以拿到這份清單。

| intent | 對應問法 |
|---|---|
| `student_profile` | 我是誰？我的基本資料 |
| `taken_courses` | 我修過哪些課？ |
| `current_courses` | 我這學期修了什麼？ |
| `personal_timetable` | 我的課表？我星期一有什麼課？ |
| `credits_summary` | 我修了多少學分？ |
| `credits_by_type` | 我必修選修各幾學分？ |
| `scores` | 我資料結構考幾分？ |
| `gpa` | 我的平均成績？ |
| `failed_courses` | 我有哪些科目不及格？ |
| `graduation_progress` | 我還差多少學分才能畢業？ |
| `certificates` | 我有哪些證照？ |

以上 11 種走規則模板（`mode = "template"`），速度是毫秒等級。

**其他問題**會是 `intent = "unknown"`，如果 `use_llm = true` 且伺服器有設定 LLM，就改由 LLM 生成 SQL（`mode = "llm"`），這時候回應時間可能要**數秒到十幾秒**，前端請做 loading 狀態。

---

# 5. warning 代碼

`warning` 不是 `null` 時，代表這次查詢有狀況。**注意：HTTP 仍然是 200，`success` 仍然是 `true`。**

| 代碼 | 意思 | 前端建議 |
|---|---|---|
| `cannot_query_other_student` | 想查別人的資料，已自動改查自己 | 顯示 `summary`（裡面已有說明） |
| `missing_student_id` | 沒有學號，無法查詢 | 提示使用者登入 |
| `student_not_found` | 查無此學號 | 顯示錯誤訊息 |
| `database_not_found` | 伺服器端資料庫尚未建立 | 顯示系統維護中 |
| `no_template_matched` | 模板沒命中且 LLM 未啟用 | 建議換個問法 |
| `llm_no_sql` | LLM 也產不出 SQL | 建議換個問法 |
| `unsafe_sql_rejected` | LLM 產生的 SQL 沒通過安全檢查 | 顯示查詢失敗 |
| `sql_execution_error` | SQL 執行失敗 | 顯示查詢失敗 |

**判斷成功與否請看 `warning`，不要只看 HTTP 狀態碼。**

```javascript
const ok = res.success && !res.data.warning;
```

---

# 6. HTTP 錯誤

| 狀態碼 | 情況 | Response |
|---|---|---|
| `400` | `query` 是空字串 | `{"detail": "query 不可以是空白"}` |
| `401` | 沒帶或帶錯 API Key | `{"detail": "API Key 不正確。"}` |
| `422` | 欄位型別錯誤、`max_rows` 超出 1～200 | FastAPI 標準驗證錯誤 |
| `500` | 伺服器內部錯誤 | `{"detail": "SQL Agent 發生錯誤：..."}` |

---

# 7. 串接範例

## JavaScript（fetch）

```javascript
const BASE_URL = "http://127.0.0.1:8001";

// 我私訊給你的 Key。不要 commit 進 Git，建議放環境變數
const API_KEY = "sk-npu-sql-xxxxxxxxxxxxxxxx";

async function askSqlAgent(question, studentId) {
  const res = await fetch(`${BASE_URL}/sql/query`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": API_KEY,
    },
    body: JSON.stringify({
      query: question,
      student_id: studentId,   // 登入者的學號，一定要傳
      use_llm: true,
      max_rows: 100,
    }),
  });

  if (res.status === 401) {
    throw new Error("API Key 沒帶或帶錯");
  }

  if (!res.ok) {
    const err = await res.json();
    throw new Error(err.detail);
  }

  const { data } = await res.json();

  if (data.warning) {
    console.warn("warning:", data.warning);
  }

  return data;
}

// 使用
const data = await askSqlAgent("我還差多少學分才能畢業？", "C110001");

document.getElementById("answer").textContent = data.summary;

// 想自己排版就用 results
data.results.forEach(row => {
  console.log(row);
});
```

## Python（requests）

```python
import os

import requests

BASE_URL = "http://127.0.0.1:8001"

# 我私訊給你的 Key
# 建議設成環境變數，不要寫死進 Git

API_KEY = os.getenv("SQL_AGENT_API_KEY", "sk-npu-sql-xxxxxxxxxxxxxxxx")


def ask_sql_agent(question, student_id):
    res = requests.post(
        f"{BASE_URL}/sql/query",
        json={
            "query": question,
            "student_id": student_id,
            "use_llm": True,
            "max_rows": 100,
        },
        headers={"X-API-Key": API_KEY},
        timeout=180,          # LLM 那條路可能很慢
    )
    res.raise_for_status()
    return res.json()["data"]


data = ask_sql_agent("我修了多少學分？", "C110001")

print(data["summary"])
print(data["results"])
```

## curl（測試用）

```bash
curl -X POST http://127.0.0.1:8001/sql/query ^
  -H "Content-Type: application/json" ^
  -H "X-API-Key: sk-npu-sql-xxxxxxxxxxxxxxxx" ^
  -d "{\"query\":\"我修了多少學分？\",\"student_id\":\"C110001\"}"
```

PowerShell：

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8001/sql/query `
  -Method Post -ContentType "application/json; charset=utf-8" `
  -Headers @{ "X-API-Key" = "sk-npu-sql-xxxxxxxxxxxxxxxx" } `
  -Body '{"query":"我修了多少學分？","student_id":"C110001"}'
```

---

# 8. 串接注意事項

## Timeout 要設長一點

`mode = "template"` 是毫秒等級，但 `mode = "llm"` 可能要**十幾秒**。建議 timeout 設 `180` 秒，或是前端先用 `use_llm: false` 快速回應，需要時再開。

## 不要在正式畫面顯示 sql 欄位

那是 Debug 用的。要做開發者面板可以放，一般使用者不需要看到。

## results 的欄位名稱會變

不同 `intent` 回傳的欄位完全不同：

```
credits_summary      → earned_credits, passed_course_count
failed_courses       → course_name, score, semester, ...
graduation_progress  → 各類型學分的統計
```

所以**不要寫死欄位名稱**。要嘛用 `summary`，要嘛用 `columns` 動態產生表格。

## 測試學號

| 學號 | 姓名 | 狀況 |
|---|---|---|
| `C110001` | 林哲宇 | 大三，83 / 130 學分，1 科不及格 |
| `C110002` | 陳品妤 | 大三，82 / 130 學分 |
| `C110003` | 黃柏睿 | 大三，50 / 130 學分，4 科不及格 |
| `C110004` | 張雅涵 | 大四，116 / 130 學分，快畢業 |
| `C110005` | 吳承翰 | 大二，42 / 130 學分 |

---

# 9. 其他 Endpoint

## GET /health

```json
{ "status": "ok", "service": "sql-agent", "auth_required": true }
```

APP 啟動時可以先打這支，確認服務有沒有活著。**不需要 API Key。**

## GET /intents

```json
{
  "service": "sql-agent",
  "intents": ["certificates", "credits_by_type", "credits_summary",
              "current_courses", "failed_courses", "gpa",
              "graduation_progress", "personal_timetable",
              "scores", "student_profile", "taken_courses"]
}
```

## GET /

```json
{
  "service": "NPU CSIE SQL Agent",
  "version": "1.1.0",
  "status": "running",
  "auth_required": true
}
```
