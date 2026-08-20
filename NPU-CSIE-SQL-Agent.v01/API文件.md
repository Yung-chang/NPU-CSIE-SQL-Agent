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

> **v1.2.0 之後，前端 / App 不需要 API Key。**
>
> App 直接連過來的話，請改走「登入拿 token」那條路（見第 10 節）：
>
> ```http
> Authorization: Bearer <登入 token>
> ```
>
> 這一節講的 API Key 是**服務對服務**用的（例如 Main Router 呼叫本服務）。
> API Key 不能放進網頁前端，F12 就看得到。

## 怎麼帶

在 Header 帶上我給你的 Key：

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
| `POST` | `/sql/query` | **主要 API：自然語言查詢** | token 或 Key |
| `POST` | `/auth/register` | 註冊帳號 | 否 |
| `POST` | `/auth/login` | **登入，拿 token** | 否 |
| `GET` | `/auth/me` | 我是誰 / 檢查登入狀態 | 否（要帶 token） |
| `POST` | `/auth/logout` | 登出 | 否（要帶 token） |
| `POST` | `/auth/password` | 修改密碼 | 否 |
| `POST` | `/auth/verify` | 用 token 換 student_id（後端專用） | 是 |

`/auth/*` 的完整說明在第 10 節。前端網頁請看根目錄的《前端對接文件.md》。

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

> **有帶登入 token 的話，這一節可以跳過。**
>
> 帶 `Authorization: Bearer <token>` 時，`student_id` 由 token 換出來，
> body 裡填什麼都會被蓋掉，前端不用管。
>
> 下面講的是「用 API Key 呼叫」時的規則（例如 Main Router）。

**用 API Key 呼叫時，請一定要傳登入者的學號。**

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

---

# 10. 登入 API（`/auth/*`）

v1.2.0 新增。帳號資料存在同一個 `npu_csie.db`，
和 `students` 表用 `student_id` 對應。

## 10-1. 為什麼登入要做在 SQL Agent

「登入」和「查個人資料」問的是同一件事：**你是哪一個 `student_id`**。

學生資料本來就在這個資料庫，帳號放同一個 DB，
登入成功直接拿到 `student_id`，不會有兩邊學號對不起來的問題。

三層要分清楚：

```text
API Key      →  你是不是我們的服務？   （服務對服務）
帳號密碼      →  你是哪一個學生？       （使用者登入）
student_id   →  只能查自己的資料       （資料隔離）
```

## 10-2. 為什麼 `/auth/login` 不需要 API Key

因為那是**瀏覽器直接打**的。

前端是網頁，程式碼在使用者的電腦上跑，
把 API Key 寫進前端，按 F12 就看得到，等於沒有保護。

所以分工是：

| Endpoint | 誰打 | 靠什麼保護 |
|---|---|---|
| `/auth/login`、`/auth/register` | 瀏覽器 / App | 帳號密碼 + 失敗鎖定 |
| `/sql/query` | 瀏覽器 / App | **登入 token** |
| `/sql/query` | 後端服務（Main Router） | API Key |
| `/auth/verify` | 後端服務（Main Router） | API Key |
| `/intents` | 後端服務 | API Key |

`/sql/query` 兩種都收，判斷邏輯在 `src/access.py`：

```text
Authorization: Bearer <token>   →  student_id 由 token 換出來（body 會被蓋掉）
X-API-Key: <key>                →  student_id 用 body 傳進來的
兩個都沒帶                       →  沒設 API Key 時放行（本機開發），有設就 401
```

`/auth/verify` 目前還沒有人用，是留給之後 Main Router 接的時候用的。

## 10-3. POST /auth/login

```json
{ "username": "C110001", "password": "C110001" }
```

成功回傳：

```json
{
  "success": true,
  "data": {
    "token": "kR7x...",
    "token_type": "Bearer",
    "expires_at": "2026-08-21T01:49:16+00:00",
    "expires_in": 43200,
    "account": {
      "username": "C110001",
      "student_id": "C110001",
      "display_name": "林哲宇",
      "role": "student",
      "last_login_at": "2026-08-20T13:49:16+00:00"
    }
  }
}
```

`/auth/*` 的錯誤 `detail` 固定是物件，**請用 `code` 判斷，不要比對中文訊息**：

```json
{ "detail": { "code": "invalid_credentials", "message": "帳號或密碼不正確" } }
```

| HTTP | code | 意思 |
|---|---|---|
| 401 | `invalid_credentials` | 帳號或密碼錯 |
| 423 | `account_locked` | 連錯 5 次，鎖 10 分鐘 |
| 403 | `account_disabled` | 帳號停用 |
| 400 | `student_not_found` | 註冊時查無此學號 |
| 400 | `weak_password` | 密碼少於 6 個字 |
| 409 | `username_taken` | 帳號重複 |
| 409 | `student_already_registered` | 這個學號已經有帳號 |
| 403 | `register_closed` | 後端關閉註冊 |

> 帳號不存在和密碼錯誤回傳完全相同的內容。
> 這是刻意的，否則可以用這支 API 掃出系統裡有哪些帳號。

## 10-4. POST /auth/verify（給後端服務用，目前還沒接）

要帶 API Key。App 直接連的話用不到這支 —— 直接帶 token 打 `/sql/query` 就好。

```json
{ "token": "kR7x..." }
```

```json
{
  "success": true,
  "data": {
    "valid": true,
    "student_id": "C110001",
    "account": { "username": "C110001", "...": "..." }
  }
}
```

token 無效或過期時回 `"valid": false`（HTTP 仍然是 200）。

**為什麼要有這一支？**

呼叫端如果直接傳 `student_id`，那是「呼叫端說了算」：

```json
{ "query": "我的成績", "student_id": "C110002" }
```

改一個學號就看得到別人的成績。

token 是 SQL Agent 自己發的、存在資料庫、會過期、可以撤銷，
所以 `student_id` 一定要由 token 換出來。

## 10-5. 安全設計

| 做法 | 為什麼 |
|---|---|
| 密碼存 PBKDF2-SHA256（26 萬次迭代 + 隨機 salt） | 不可還原；salt 讓相同密碼有不同雜湊，擋彩虹表 |
| 資料庫只存 `sha256(token)`，不存 token 本身 | DB 外洩也不能直接冒用已登入的身分 |
| 比對用 `secrets.compare_digest` | 固定時間比對，擋時間差攻擊 |
| 連錯 5 次鎖 10 分鐘 | 擋暴力猜密碼 |
| `accounts` / `sessions` 不在 `sql_guard` 白名單 | LLM 生出 `SELECT * FROM accounts` 也會被擋 |
| `get_schema_description()` 過濾掉這兩張表 | 連讓 LLM「知道有這張表」都不要 |
| 改密碼會刪掉該帳號所有 session | 密碼換了，舊的登入狀態就不該還能用 |

## 10-6. 建立測試帳號

```bash
python init_auth.py            # 幫 students 表裡的每個學生開一組帳號
python init_auth.py --list     # 只列出目前有哪些帳號
python init_auth.py --reset    # 把密碼全部重設回預設值
```

預設帳號密碼都是學號（`C110001` / `C110001`）。

注意 `init_db.py --force` 會重建整個資料庫，帳號也會一起消失，
所以順序是：

```bash
python init_db.py --force
python init_auth.py
```

## 10-7. 相關設定（`.env`）

```bash
AUTH_TOKEN_TTL_HOURS=12      # token 幾小時過期
AUTH_MAX_FAILED=5            # 密碼錯幾次鎖起來
AUTH_LOCK_MINUTES=10         # 鎖多久
AUTH_ALLOW_REGISTER=true     # 要不要開放註冊
CORS_ALLOW_ORIGINS=*         # 允許哪些前端網址（逗號分隔）
```
