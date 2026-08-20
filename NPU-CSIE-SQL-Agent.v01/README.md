# NPU CSIE SQL Agent

國立澎湖科技大學資訊工程系 RAG Multi-Agent 小組專題中的 **SQL Agent**。

SQL Agent 的主要工作是：

> 根據使用者的自然語言問題，把問題轉成安全的 SQL，查詢學生的個人資料（選課紀錄、成績、已修學分、個人課表、畢業進度、證照），並透過 REST API 提供給 APP、其他 Agent 或主系統使用。

---

# 1. 專案目的

Retrieval Agent 負責「公開資料」，SQL Agent 負責「個人資料」。

兩者的差別：

```text
Retrieval Agent
→ 113級最低畢業學分是多少？
→ 答案在規章文件裡，對每個學生都一樣

SQL Agent
→ 我修了多少學分？
→ 答案在資料庫裡，每個學生都不一樣
```

目前支援的查詢類型：

- 個人基本資料
- 已修課程 / 選課紀錄
- 各科成績
- 學分統計（總學分、專業必修 / 專業選修 / 通識 / 共同必修）
- 學業平均（學分加權平均）
- 不及格科目
- 個人課表
- 畢業進度（還差幾學分）
- 已取得證照

---

# 2. SQL Agent 系統架構

整體 Pipeline：

```text
User Query
    │
    ▼
Intent Router
    │
    ├── student_profile
    ├── taken_courses
    ├── current_courses
    ├── personal_timetable
    ├── credits_summary
    ├── credits_by_type
    ├── scores
    ├── gpa
    ├── failed_courses
    ├── graduation_progress
    ├── certificates
    └── unknown
    │
    ▼
Parameter Extraction
    │
    ├── student_id
    ├── semester
    ├── course_name
    ├── course_type
    ├── weekday
    └── status
    │
    ▼
┌────────────────────────────┐
│ 規則模板（Template）        │  ← 優先
└────────────────────────────┘
    │
    ▼ 沒命中
┌────────────────────────────┐
│ LLM 生成 SQL（Fallback）    │  ← 選用
└────────────────────────────┘
    │
    ▼
SQL Guard（安全檢查）
    │
    ▼
SQLite（唯讀連線）
    │
    ▼
Formatter（中文摘要）
    │
    ▼
FastAPI
    │
    ▼
APP / Retrieval Agent / Graph Agent / Main Router
```

---

# 3. 為什麼要「規則模板 + LLM」兩套？

這是本專題的一個設計重點。

## 規則模板

```text
優點
→ 不用 API Key
→ 不會產生錯誤的 SQL
→ 完全不可能被 SQL Injection
→ Demo 時結果穩定
→ 速度快（毫秒等級）

缺點
→ 只能回答事先想到的問題
```

## LLM 生成 SQL

```text
優點
→ 可以回答沒想過的問題

缺點
→ 需要 API Key（要錢）
→ 可能產生錯誤 SQL
→ 有安全風險
→ 網路不通就掛掉
```

## 本專案的做法

```text
先跑規則模板
    │
    ├── 命中 → 直接用（99% 的情況）
    │
    └── 沒命中 → 才交給 LLM
                    │
                    ▼
                 SQL Guard 檢查
                    │
                    ├── 通過 → 執行
                    └── 不通過 → 拒絕
```

**LLM 產生的 SQL 永遠不會直接執行，一定要先過 Guard。**

---

# 4. 與其他 Agent 的關係

```text
                    使用者
                      │
                      ▼
                     APP
                      │
                      ▼
                Main Router
                      │
        ┌─────────────┼─────────────┬─────────────┐
        │             │             │             │
        ▼             ▼             ▼             ▼
 Retrieval Agent   SQL Agent    Web Agent    Graph Agent
        │             │             │             │
        └─────────────┴──────┬──────┴─────────────┘
                             │
                             ▼
                        Answer / LLM
```

各 Agent 負責範圍：

```text
Retrieval Agent
→ 校規、課程規劃、公開課表、畢業門檻、證照規定
→ 語意文件搜尋

SQL Agent          ← 本專案
→ 學生個人資料
→ 已修課程、成績、已修學分
→ 個人課表、選課紀錄
→ 個人畢業進度

Web Agent
→ 澎科大官網即時資訊
→ 最新公告、招生、徵才

Graph Agent
→ 課程先修關係、課程推薦
```

## 整合範例

這是 Multi-Agent 最有價值的地方：

```text
使用者問：「我還能不能畢業？」

Retrieval Agent
→ 畢業要求 = 130 學分

SQL Agent
→ 已修 = 83 學分

        ↓

Main Agent
→ 你目前還差 47 學分
```

---

# 5. 使用技術

```text
Python 3.12
FastAPI
Uvicorn
SQLite（Python 內建，不用安裝）
Pydantic
Regular Expression
```

刻意**沒有**使用：

```text
SQLAlchemy      → 想讓組員直接看到 SQL 長什麼樣子
openai 套件     → 用標準函式庫的 urllib 就夠，少一個安裝步驟
python-dotenv   → 自己寫二十幾行就夠（src/env_loader.py）
```

---

# 6. 專案結構

```text
NPU-CSIE-SQL-Agent/
│
├── data/
│   ├── schema.sql          建表
│   ├── auth_schema.sql     帳號 / 登入狀態的表
│   └── seed.sql            測試用假資料
│
├── src/
│   ├── __init__.py
│   ├── db.py               資料庫連線 / 唯讀查詢
│   ├── intent_router.py    問題分類
│   ├── param_extractor.py  抽取查詢條件
│   ├── sql_templates.py    安全 SQL 模板
│   ├── sql_guard.py        SQL 安全檢查
│   ├── llm_sql.py          LLM Fallback
│   ├── api_auth.py         對外 API Key 驗證（服務對服務）
│   ├── auth.py             帳號密碼登入（使用者）
│   ├── auth_api.py         /auth/* 的 HTTP 層
│   ├── access.py           /sql/query 收 token 還是 API Key
│   ├── env_loader.py       讀取 .env（零依賴）
│   ├── formatter.py        中文摘要
│   └── sql_agent.py        核心 Pipeline
│
├── test/
│   ├── test_intent_router.py
│   ├── test_param_extractor.py
│   ├── test_sql_guard.py
│   ├── test_api_auth.py
│   ├── test_auth.py
│   └── test_sql_agent.py
│
├── npu_csie.db             資料庫（自動產生，不進 Git）
│
├── api.py                  FastAPI
├── main.py                 Command Line 測試
├── init_db.py              建立資料庫
├── init_auth.py            建立登入帳號
├── check_db.py             檢查資料庫
├── test_llm_fallback.py    LLM Fallback 實測腳本
├── API文件.md              給前端 / Main Router 的 API 說明
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

---

# 7. 資料庫 Schema

## `students`　學生

```text
student_id      學號（Primary Key）
name            姓名
department      系所
cohort          級別，例如 113
grade_level     年級 1~4
enrolled_year   入學學年度
status          在學 / 休學 / 畢業
```

## `courses`　課程

```text
course_code     課程代碼（Primary Key）
course_name     課程名稱
course_type     必修 / 選修 / 通識 / 共同必修
credits         學分
section         大一上 / 大二下 ...
teacher         教師
room            教室
weekday         星期一 ...
period          節次，例如 1-2
```

課程代碼 `0115`～`0580` 與 Retrieval Agent 的 `timetable.txt` 一致，方便兩個 Agent 交叉比對。

## `course_type` 為什麼有四種？

因為畢業學分是分開計算的：

```text
必修        專業必修，資工系開的課       60 學分
選修        專業選修，資工系開的課       40 學分
通識        通識中心開的課               14 學分
共同必修    國文、英文、體育、服務教育   16 學分
```

**這四種一定要分開。**

如果把共同必修也標成「必修」，畢業進度會把國文、體育算進專業必修 60 學分裡，算出來的「還差幾學分」就是錯的。

`param_extractor.py` 抽取條件時也要注意順序 —— 「共同必修」裡面有「必修」兩個字，如果先比對「必修」就會誤判。

## `enrollments`　選課紀錄

```text
enrollment_id   流水號
student_id      學號
course_code     課程代碼
semester        學期，例如 115-1
score           成績（修習中為 NULL）
status          通過 / 不及格 / 修習中 / 退選
```

這是最核心的表。所有學分統計都是從這裡算出來的。

## `graduation_requirements`　畢業學分門檻

```text
cohort              級別
category            專業必修 / 專業選修 / 通識必選 / 共同必選修 / 最低畢業學分
required_credits    需要的學分數
```

數字來自 Retrieval Agent 的 `graduation_requirements.txt`。

這裡存「數字」是為了讓 SQL 可以直接計算畢業進度。條文式的規定文字仍然由 Retrieval Agent 回答。

注意 `category` 和 `courses.course_type` 的名稱**不一樣**：

```text
graduation_requirements.category  ←→  courses.course_type

專業必修                          ←→  必修
專業選修                          ←→  選修
通識必選                          ←→  通識
共同必選修                        ←→  共同必修
```

對應關係寫在 `sql_templates.py` 的 `build_graduation_progress()` 裡。

新增課程類型時記得同步修改，否則那一類的學分會一直算成 0。

## `student_certificates`　學生證照

```text
cert_id         流水號
student_id      學號
cert_name       證照名稱
earned_date     取得日期
```

---

# 8. 測試資料

`data/seed.sql` 裡有 5 位虛構學生：

```text
C110001  林哲宇  大三  已修 83 學分  還差 47  有 1 科不及格  CCNA
C110002  陳品妤  大三  已修 82 學分  還差 48  成績優異       CCNA、OCJP
C110003  黃柏睿  大三  已修 50 學分  還差 80  有 4 科不及格  無
C110004  張雅涵  大四  已修 116 學分 還差 14  接近畢業       CCNA、CEH
C110005  吳承翰  大二  已修 42 學分  還差 88  一般           無
```

每位學生的修課紀錄涵蓋四種類型：專業必修、專業選修、通識、共同必修。

課程資料共 63 門：

```text
資工系專業科目    46 門
共同必選修        10 門（國文、英文、體育、服務教育⋯）
通識               7 門
```

**這些都是假資料，不是真的學生。**

刻意設計成各種情況（成績好 / 成績差 / 快畢業 / 剛入學），方便測試各種查詢。

---

# 9. 建立 Conda 環境

建議 Python：

```text
Python 3.12
```

建立：

```bash
conda create -n sql-agent python=3.12
```

啟動：

```bash
conda activate sql-agent
```

Terminal 正常會出現：

```text
(sql-agent)
```

---

# 10. 安裝套件

專案根目錄執行：

```bash
python -m pip install -r requirements.txt
```

`requirements.txt`：

```text
fastapi
uvicorn
pydantic
requests
pytest
httpx      ← API 測試用（fastapi.testclient 需要）
```

注意：**不需要安裝 SQLite**。SQLite 是 Python 內建的。

---

# 11. 第一次啟動專案

確認 Terminal 位於：

```text
NPU-CSIE-SQL-Agent/
```

執行：

```bash
python init_db.py
```

系統將：

```text
data/schema.sql
    ↓
建立資料表
    ↓
data/seed.sql
    ↓
寫入測試資料
    ↓
npu_csie.db
```

要重建資料庫：

```bash
python init_db.py --force
```

不要測試資料，只要空的表：

```bash
python init_db.py --no-seed
```

---

# 12. 檢查資料庫

```bash
python check_db.py
```

會顯示：

```text
1. 各資料表筆數
2. 學生清單
3. 修課狀態分佈
4. 每位學生已通過學分
5. 資料完整性檢查
```

正常的輸出大概像這樣：

```text
students                    5 筆
courses                     46 筆
enrollments                 118 筆
graduation_requirements     5 筆
student_certificates        5 筆

找不到對應課程的選課紀錄：0 筆　OK
找不到對應學生的選課紀錄：0 筆　OK
```

---

# 13. Command Line 測試

可以先不用 API，直接：

```bash
python main.py
```

例如：

```text
請輸入學號（直接 Enter 使用 C110001）：

請輸入你想查詢的問題：我還差多少學分才能畢業？
```

會顯示 Intent、抽出的參數、實際執行的 SQL 和中文摘要。

這對 Debug 很有用，可以直接看到問題被判成哪一種 Intent。

---

# 14. 啟動 SQL Agent API

執行：

```bash
python -m uvicorn api:app --reload --port 8001
```

成功後會看到：

```text
Uvicorn running on http://127.0.0.1:8001
```

## 為什麼用 8001？

因為 Retrieval Agent 已經佔用 8000。

小組建議的 Port 分配：

```text
8000    Retrieval Agent
8001    SQL Agent
8002    Web Agent
8003    Graph Agent
8080    Main Router / APP
```

---

# 14-1. API Key 認證

## 兩個 Key 不要搞混

專案裡有兩個都叫 Key 的東西，方向完全相反：

```text
SQL_AGENT_API_KEY   別人打進來要帶的      ← 本節在講這個
LLM_API_KEY         本服務打去 LLM 要帶的  ← 第 25 節
```

## 為什麼需要

服務一旦加上 `--host 0.0.0.0` 開在區網，同網段的任何人都能直接打 `/sql/query`，
而這支 API 查的是**學生個人成績**。加一把 Key，至少要知道 Key 才叫得動。

但要講清楚它的極限：

```text
API Key    →  你是不是我們的 APP？
student_id →  你是哪一個學生？
```

**API Key 不能取代 student_id 的身分隔離。** 兩層都要有。

## 產生一把 Key

```bash
python -c "import secrets; print('sk-npu-sql-' + secrets.token_urlsafe(24))"
```

## 設定（伺服器端）

寫進 `.env`：

```ini
SQL_AGENT_API_KEY=sk-npu-sql-xxxxxxxxxxxxxxxx
```

可以逗號分隔多把，一人一把，之後要停掉誰不會影響其他人：

```ini
SQL_AGENT_API_KEY=app的Key,router的Key
```

**沒有設定 `SQL_AGENT_API_KEY` 就完全不驗證**，行為和加這個功能之前一樣。
組員 clone 下來本機測試不用先要 Key。

## 哪些 Endpoint 要帶

| Endpoint | 要 Key？ |
|---|---|
| `GET /` | 否 |
| `GET /health` | 否 |
| `GET /intents` | **是** |
| `POST /sql/query` | **是** |

`/health` 故意不擋，Main Router 不用拿到 Key 也能做健康檢查。
它的回應會告訴你這台服務有沒有開驗證：

```json
{ "status": "ok", "service": "sql-agent", "auth_required": true }
```

## 呼叫（客戶端）

兩種帶法擇一，效果一樣：

```http
X-API-Key: sk-npu-sql-xxxxxxxxxxxxxxxx
```

```http
Authorization: Bearer sk-npu-sql-xxxxxxxxxxxxxxxx
```

Key 錯或沒帶，回 `401`：

```json
{ "detail": "API Key 不正確。" }
```

## 在 /docs 上測

開 <http://127.0.0.1:8001/docs>，右上角有 **Authorize** 按鈕，
填進去之後底下每一支都會自動帶 Key。

## Key 不要進 Git

`.env` 已經在 `.gitignore` 裡。給組員 Key 請走私訊，
**不要**寫在 README、commit message 或截圖裡。

---

# 14-2. 登入功能（帳號密碼）

v1.2.0 新增。組員的前端需要「登入」畫面，帳號資料就放在這個 Agent。

## 為什麼登入做在 SQL Agent

因為「登入」和「查個人資料」問的其實是同一件事：

```text
你是哪一個 student_id？
```

學生資料本來就在 `npu_csie.db`，帳號放同一個資料庫，
登入成功直接拿到 `student_id`，不會有兩邊學號對不起來的問題。

## 三層權限不要搞混

```text
API Key      →  你是不是我們的服務？    src/api_auth.py
帳號密碼      →  你是哪一個學生？        src/auth.py
student_id   →  只能查自己的資料        src/sql_agent.py
```

三層是**疊加**的，不是三選一。

## 建立帳號

```bash
python init_auth.py            # 幫每個學生開一組帳號（帳號密碼都是學號）
python init_auth.py --list     # 看目前有哪些帳號
python init_auth.py --reset    # 密碼全部重設回預設值
```

`init_db.py --force` 會重建整個資料庫，帳號也會一起消失，所以順序是：

```bash
python init_db.py --force
python init_auth.py
```

## 測一下

```bash
curl -X POST http://127.0.0.1:8001/auth/login \
  -H "Content-Type: application/json" \
  -d "{\"username\":\"C110001\",\"password\":\"C110001\"}"
```

或直接在 <http://127.0.0.1:8001/docs> 上按 Try it out。

## 前端拿到 token 之後要做什麼

組員的 App 是**直接連這個 Agent**，所以流程很短：

```text
App  ──登入──→  /auth/login   拿 token
App  ──提問──→  /sql/query    Header 帶 Authorization: Bearer <token>
                    │
                    └─ student_id 由 token 換出來
```

`/sql/query` 收兩種身分（判斷邏輯在 `src/access.py`）：

| 帶什麼 | 誰在用 | student_id 從哪來 |
|---|---|---|
| `Authorization: Bearer <token>` | App | **token**（body 填了也會被蓋掉） |
| `X-API-Key: <key>` | 後端服務（如 Main Router） | body |
| 兩個都沒帶 | 自己本機測 | body（只有沒設 API Key 時放行） |

**App 不需要 API Key。** Key 寫進網頁前端，按 F12 就看得到，等於沒有保護。

`student_id` 一定要由 token 換出來，不能讓前端自己傳，
不然改一個學號就看得到別人的成績。

`/auth/verify` 是留給之後 Main Router 接的時候用的（拿 token 換 student_id），
現在沒有人用，但先做好了。

## 安全設計

| 做法 | 為什麼 |
|---|---|
| 密碼存 PBKDF2-SHA256（26 萬次 + 隨機 salt） | 不可還原；salt 讓相同密碼有不同雜湊 |
| 只存 `sha256(token)`，不存 token 本身 | 資料庫外洩也不能直接冒用登入身分 |
| `secrets.compare_digest` 比對 | 固定時間，擋時間差攻擊 |
| 連錯 5 次鎖 10 分鐘 | 擋暴力猜密碼 |
| 帳號不存在／密碼錯回同一個訊息 | 不讓人掃出有哪些帳號 |
| `accounts`、`sessions` 不在 `sql_guard` 白名單 | LLM 生出查帳號的 SQL 也會被擋 |
| `get_schema_description()` 過濾掉這兩張表 | 連讓 LLM 知道有這張表都不要 |

## 相關設定

```bash
AUTH_TOKEN_TTL_HOURS=12      # token 幾小時過期
AUTH_MAX_FAILED=5            # 密碼錯幾次鎖起來
AUTH_LOCK_MINUTES=10         # 鎖多久
AUTH_ALLOW_REGISTER=true     # 要不要開放註冊
CORS_ALLOW_ORIGINS=*         # 允許哪些前端網址
```

完整 API 規格見 `API文件.md` 第 10 節。

---

# 15. Swagger API 文件

瀏覽器開啟：

```text
http://127.0.0.1:8001/docs
```

可以直接測試：

```text
GET  /
GET  /health
GET  /intents
POST /sql/query

POST /auth/register
POST /auth/login
GET  /auth/me
POST /auth/logout
POST /auth/password
POST /auth/verify
```

右上角的 **Authorize** 有兩格：

```text
APIKeyHeader   →  服務對服務的 X-API-Key
HTTPBearer     →  /auth/login 拿到的使用者 token
```

---

# 16. Health Check

Endpoint：

```http
GET /health
```

成功：

```json
{
  "status": "ok",
  "service": "sql-agent",
  "auth_required": true
}
```

`auth_required` 代表這台服務有沒有開 API Key 驗證，見第 14-1 節。
這支不需要帶 Key。

---

# 17. SQL Query API

Endpoint：

```http
POST /sql/query
```

Request：

```json
{
  "query": "我還差多少學分才能畢業？",
  "student_id": "C110001",
  "use_llm": true,
  "max_rows": 100
}
```

---

# 18. Request 欄位

## `query`

```text
型態：string
必填：是
```

例如：

```text
我修了多少學分？
```

## `student_id`

```text
型態：string
必填：否（但強烈建議填）
```

登入學生的學號。

**這個欄位很重要，請看第 24 節的安全性說明。**

## `use_llm`

```text
型態：boolean
預設：true
```

規則模板沒命中時，是否允許 LLM 生成 SQL。

沒有設定 `LLM_API_KEY` 的話，這個欄位不會有作用。

## `max_rows`

```text
型態：integer
最小：1
最大：200
預設：100
```

---

# 19. 固定 Response 格式

成功：

```json
{
  "success": true,
  "data": {
    "query": "...",
    "intent": "...",
    "mode": "template",
    "student_id": "C110001",
    "extracted_params": {},
    "sql": "SELECT ...",
    "sql_params": [],
    "columns": [],
    "row_count": 0,
    "results": [],
    "summary": "...",
    "warning": null
  }
}
```

**不論成功或失敗，欄位都一樣。**

這是刻意設計的。APP 不用寫一堆 `if` 去判斷回來的東西有沒有某個欄位。

查不到資料時：

```text
row_count = 0
results = []
warning = 說明原因
summary = 給使用者看的中文說明
```

---

# 20. Intent 一覽

| Intent | 說明 | 範例問題 |
|---|---|---|
| `student_profile` | 個人基本資料 | 我的基本資料是什麼？ |
| `taken_courses` | 修過哪些課 | 我修過哪些課？ |
| `current_courses` | 這學期修什麼 | 我這學期修什麼？ |
| `personal_timetable` | 個人課表 | 我星期一有什麼課？ |
| `credits_summary` | 總學分 | 我修了多少學分？ |
| `credits_by_type` | 必修 / 選修學分 | 我必修和選修各幾學分？ |
| `scores` | 成績 | 我資料結構考幾分？ |
| `gpa` | 平均成績 | 我的平均成績是多少？ |
| `failed_courses` | 不及格科目 | 我有哪些科目不及格？ |
| `graduation_progress` | 畢業進度 | 我還差多少學分才能畢業？ |
| `certificates` | 已取得證照 | 我考到哪些證照？ |
| `unknown` | 無法判斷 | （會嘗試 LLM Fallback） |

可以呼叫 `GET /intents` 取得這份清單。

---

# 21. `mode` 欄位

```text
template    用規則模板（正常情況）
llm         用 LLM 生成的 SQL
none        沒有執行任何 SQL（通常是出錯了）
```

Demo 時如果 `mode` 一直是 `template`，代表系統運作正常。

---

# 22. `warning` 欄位

| warning | 意思 | 怎麼處理 |
|---|---|---|
| `null` | 正常 | － |
| `missing_student_id` | 沒有學號 | APP 要傳 `student_id` |
| `student_not_found` | 查無此學生 | 確認學號是否正確 |
| `database_not_found` | 找不到資料庫 | 執行 `python init_db.py` |
| `no_template_matched` | 規則模板沒命中 | 換個問法，或啟用 LLM |
| `llm_no_sql` | LLM 也生不出 SQL | 這個問題可能不該問 SQL Agent |
| `unsafe_sql_rejected` | LLM 的 SQL 沒過安全檢查 | 正常的防護行為 |
| `sql_execution_error` | SQL 執行失敗 | 看 `detail` 的錯誤訊息 |

---

# 23. Result 格式

`results` 是一個陣列，欄位會隨 Intent 不同而不同。

`columns` 會告訴你這次有哪些欄位。

## 例：`personal_timetable`

```json
{
  "course_name": "作業系統",
  "course_type": "必修",
  "credits": 3,
  "weekday": "星期一",
  "period": "5",
  "teacher": "蘇怡仁",
  "room": "多功能教室",
  "semester": "115-1"
}
```

## 例：`credits_summary`

```json
{
  "earned_credits": 59,
  "passed_course_count": 21
}
```

## 例：`graduation_progress`

```json
{
  "category": "專業必修",
  "required_credits": 60,
  "earned_credits": 47
}
```

---

# 24. 安全性（重要）

## 學號優先序

```text
1. API 傳入的 student_id   ← 最優先
2. 問題文字裡出現的學號
```

為什麼要這樣設計？

```text
如果學生 A 打：

    「C110002 修了多少學分？」

而 APP 沒有傳 student_id

→ 系統會查出 C110002 的資料
→ 這是資料外洩
```

**所以 APP 一定要從登入狀態拿到學號，用 `student_id` 欄位傳進來。**

只要有傳 `student_id`，問題文字裡打誰的學號都沒用。

## 三層防護

```text
第 1 層　參數化查詢
        使用者輸入只會變成參數，永遠不會拼進 SQL 字串

第 2 層　SQL Guard
        只允許 SELECT
        禁止 INSERT / UPDATE / DELETE / DROP / PRAGMA / ATTACH
        禁止多語句（防 ; DROP TABLE）
        禁止註解（防 -- 註解掉後面的條件）
        資料表白名單
        自動補 LIMIT

第 3 層　唯讀連線
        SQLite 用 mode=ro 開啟
        就算前兩層都被繞過，資料庫也寫不進去
```

`test/test_sql_guard.py` 有完整的攻擊測試。

---

# 25. LLM Fallback（選用）

**不設定也可以正常使用。** 只是少掉 LLM Fallback，只剩規則模板。

## 設定方式

複製 `.env.example` 成 `.env`，填入：

```text
LLM_API_KEY=sk-xxxxxxxxxxxx
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```

支援任何 OpenAI 相容的 API：

```text
OpenAI
Groq
Ollama（本機跑，免費）
vLLM
```

用 Ollama 的話（本機跑，完全免費）：

```text
LLM_API_KEY=ollama
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen2.5:7b
LLM_TIMEOUT=120
```

`LLM_API_KEY` 隨便填非空字串即可，Ollama 不驗證，
但程式要靠它判斷「有沒有啟用」。

`LLM_TIMEOUT` 建議設 120，因為本地模型比雲端慢很多。

## `.env` 怎麼被讀到的？

`src/env_loader.py`，二十幾行的自製讀取器。

**沒有用 `python-dotenv`**，因為這功能很短，自己寫可以少一個安裝步驟。

規則：

```text
手動 set 的環境變數優先權高於 .env
找不到 .env 不會報錯
支援 # 註解、空行、export 前綴、引號
```

## 確認有沒有啟用

執行 `python main.py`，第一行會顯示：

```text
LLM Fallback：啟用
```

或

```text
LLM Fallback：未啟用（只用規則模板）
```

---

# 25-1. LLM Fallback 實測紀錄

這一節記錄實際接上 LLM 之後發現的問題。

**實測環境**

```text
模型      qwen2.5:7b（本地 Ollama，免費）
硬體      一般筆電
速度      每題 6~12 秒
測試腳本  test_llm_fallback.py
測試問題  4 題，都是規則模板接不住的（intent = unknown）
```

**結果：三輪迭代**

| 輪次 | 執行成功 | 答案正確 | 這一輪發現的問題 |
|---|---|---|---|
| 第 1 輪 | 3/3 | **1/3** | 猜學年度、只回一筆漏掉並列 |
| 第 2 輪 | 4/4 | **3/4** | 過度過濾 course_type、用了 `CONCAT()` |
| 第 3 輪 | 4/4 | **4/4** | `LIMIT 1, 200` 悄悄跳過第一名 |

最終 4/4 全對。

## 三種錯誤，三種性質

這是本節最重要的部分。LLM 生成 SQL 的錯誤**不是同一類**，防禦方式也不一樣。

### 錯誤一：領域知識缺口

問「我大二那年修了幾門課？」，模型寫出：

```sql
WHERE e.semester LIKE '112%'
```

**它是用猜的。** 這位學生 `enrolled_year = 113`，大二應該是 114-1 和 114-2。
結果查出 0 筆。

語法完全正確、JOIN 正確、`WHERE student_id` 也有加。
問題在於「大二對應哪個學年度」這件事**schema 裡沒寫**，模型無從得知。

**防禦方式：Prompt 補上領域慣例 + few-shot 範例**

修正後模型寫出：

```sql
AND CAST(SUBSTR(e.semester, 1, 3) AS INTEGER)
    = CAST(s.enrolled_year AS INTEGER) + 1
```

### 錯誤二：SQL 方言誤用

模型寫出 `CONCAT('%', ..., '-%')`。

`CONCAT()` 是 MySQL 的函式。SQLite 要到 **3.44 版（2023 年）**才有。

**這個錯很陰險**：在開發者的電腦上跑得動（新版 SQLite），
在組員的電腦上直接報錯（舊版）。「在我電腦上可以」的經典案例。

**防禦方式：Prompt 明列禁用函式，並指定正確寫法（`||`）**

### 錯誤三：語意陷阱 ← 最危險

Prompt 寫「不要只用 `LIMIT 1`」，模型就寫成：

```sql
ORDER BY total_credits DESC
LIMIT 1, 200
```

但 SQLite 的 `LIMIT a, b` 意思是 **`LIMIT b OFFSET a`** —— 跳過 a 筆。

實際效果：

```text
應該回傳：114-2(22)  114-1(22)  113-1(22)  113-2(17)
實際回傳：           114-1(22)  113-1(22)  113-2(17)
                     ↑ 最高分的那筆被跳過了
```

**語法合法、Guard 原本會放行、執行成功、結果看起來很正常，但答案默默錯了。**

這種錯誤光靠 Prompt **擋不住**，因為模型並不覺得自己寫錯。

**防禦方式：SQL Guard 強制拒絕**

```python
if re.search(r"\blimit\s+\d+\s*,\s*\d+", lowered):
    raise UnsafeSQLError("不允許 LIMIT offset, count 的寫法")
```

明確寫 `LIMIT 20 OFFSET 5` 仍然允許，因為意圖清楚。

## 結論

```text
Prompt 能解決  →  知識缺口、方言誤用
Prompt 解決不了 →  語意陷阱

所以「LLM 生成的 SQL 一定要過 Guard」不是紙上談兵，
是實測出來的必要防線。
```

另外值得記錄的正面發現：

```text
四題的 SQL 全部都正確加上了 WHERE student_id
沒有發生任何一次資料洩漏
```

安全規則（Prompt 第 8 條 + 呼叫端強制帶入 student_id）是有效的。

## 怎麼重現這個實驗

```bash
python init_db.py --force
python test_llm_fallback.py
```

`test_llm_fallback.py` 會分四個檢查點逐題驗證：

```text
[1] LLM 有沒有回應      → 失敗代表連線設定錯
[2] 清理 markdown       → 失敗代表輸出格式沒處理好
[3] SQL Guard           → 失敗代表 Prompt 規則沒講清楚
[4] 執行                → 失敗代表 schema 理解錯誤
```

並額外檢查結果裡有沒有出現其他學生的 `student_id`。

---

# 26. 執行測試

```bash
python -m pytest test/ -v
```

正常會全部通過：

```text
121 passed
```

測試涵蓋：

```text
test_intent_router.py      問題分類是否正確
test_param_extractor.py    參數抽取是否正確
test_sql_guard.py          SQL 注入攻擊是否被擋下
test_api_auth.py           API Key 驗證是否正確
test_sql_agent.py          端到端查詢是否正確
```

`test_sql_agent.py` 會自己建一個暫時的資料庫，**不會動到你的 `npu_csie.db`**。

---

# 27. APP 組員 Python 使用方法

安裝：

```bash
pip install requests
```

程式：

```python
import requests


URL = "http://127.0.0.1:8001/sql/query"


# 我私訊給你的那把 Key
# 正式一點的做法是放環境變數，不要寫死在程式裡

API_KEY = "sk-npu-sql-xxxxxxxxxxxxxxxx"


payload = {
    "query": "我還差多少學分才能畢業？",
    "student_id": "C110001"
}


response = requests.post(
    URL,
    json=payload,
    headers={"X-API-Key": API_KEY}
)


if response.status_code == 200:

    result = response.json()

    if result["success"]:

        data = result["data"]

        # 最簡單的用法：直接顯示中文摘要

        print(data["summary"])

        # 需要細節的話用 results

        for item in data["results"]:

            print(item)

else:

    print(
        "API Error：",
        response.status_code
    )
```

---

# 28. APP 組員 JavaScript 使用方法

```javascript
// 我私訊給你的那把 Key

const API_KEY = "sk-npu-sql-xxxxxxxxxxxxxxxx";


async function querySQLAgent(query, studentId) {

    const response = await fetch(
        "http://127.0.0.1:8001/sql/query",
        {
            method: "POST",

            headers: {
                "Content-Type": "application/json",
                "X-API-Key": API_KEY
            },

            body: JSON.stringify({
                query: query,
                student_id: studentId
            })
        }
    );

    if (!response.ok) {
        throw new Error(
            `SQL Agent Error: ${response.status}`
        );
    }

    const result = await response.json();

    return result.data;
}
```

使用：

```javascript
const data = await querySQLAgent(
    "我這學期修什麼？",
    "C110001"
);

console.log(data.summary);

console.log(data.results);
```

---

# 29. APP 組員最短懶人包

```text
1. Base URL：http://SQL_Agent_IP:8001

2. 先測：GET /health
       回應裡的 auth_required 告訴你要不要帶 Key

3. 主要 API：POST /sql/query

4. Header 一定要帶：
       Content-Type: application/json
       X-API-Key: <我私訊給你的 Key>

5. Request 一定要帶：
       query
       student_id      ← 從登入狀態拿

6. 顯示答案最快的方式：
       data.summary    ← 已經是完整的中文句子

7. 要做漂亮 UI 的話：
       data.results    ← 結構化資料
       data.columns    ← 這次有哪些欄位

8. 收到 401 = Key 沒帶或帶錯
```

APP **不需要**：

```text
直接 import sql_agent.py
直接操作 SQLite
自己寫 SQL
理解 Intent Router
```

---

# 30. 其他電腦如何連 SQL Agent？

預設：

```text
127.0.0.1
```

只能自己電腦使用。

同一個區域網路的話，改成：

```bash
python -m uvicorn api:app --host 0.0.0.0 --port 8001
```

查詢 IP（Windows）：

```bash
ipconfig
```

例如：

```text
IPv4 Address:

192.168.1.103
```

其他組員可以呼叫：

```text
http://192.168.1.103:8001/sql/query
```

注意：

- 兩台電腦需可以互相連線
- Windows Firewall 可能會阻擋 Port 8001
- 正式部署時應改用正式 Server / Container

---

# 31. 修改資料後怎麼辦？

如果修改：

```text
data/schema.sql
data/seed.sql
```

請重建資料庫：

```bash
python init_db.py --force
python check_db.py
```

不用重啟 API，因為每次查詢都會重新連線。

---

# 32. 哪些修改不用重建資料庫？

如果只修改：

```text
intent_router.py
param_extractor.py
sql_templates.py
formatter.py
api.py
```

不用重建資料庫。

用 `--reload` 啟動的話，API 會自動重新載入。

---

# 33. API Error Code

## 200

```text
200 OK
```

注意：**查不到資料也是 200**。

不要用 HTTP status 判斷有沒有查到，要看 `data.row_count`。

## 400

Query 是空白：

```json
{
  "query": "",
  "student_id": "C110001"
}
```

Response：

```json
{
  "detail": "query 不可以是空白"
}
```

## 422

Request 格式錯誤。

例如：

```json
{
  "query": "我修了多少學分？",
  "max_rows": 999
}
```

因為 `max_rows` 最大是 200。

## 500

SQL Agent 內部發生錯誤。

例如：

```text
資料庫不存在
資料表不存在
SQL 語法錯誤
```

---

# 34. 常見問題

## 找不到資料庫

```text
FileNotFoundError: 找不到資料庫
```

執行：

```bash
python init_db.py
```

## 資料庫已存在

```text
FileExistsError: 資料庫已存在
```

如果確定要重建：

```bash
python init_db.py --force
```

## `warning: missing_student_id`

APP 沒有傳 `student_id`，問題裡也沒有學號。

正確做法是 APP 從登入狀態拿學號傳進來。

測試的時候可以直接在問題裡寫學號：

```text
C110001 修了多少學分？
```

## `warning: no_template_matched`

規則模板沒有對應這個問題。

依序檢查：

```text
1. 這個問題真的該問 SQL Agent 嗎？
   （公開資訊應該問 Retrieval Agent）

2. 換個問法試試看
   「學分」→「我修了多少學分？」

3. 需要的話，在 intent_router.py 加關鍵字

4. 或在 sql_templates.py 加一個新模板
```

## `warning: unsafe_sql_rejected`

LLM 產生的 SQL 沒通過安全檢查。

**這是正常的防護行為，不是 Bug。**

Response 的 `sql` 欄位會顯示被擋下來的 SQL，可以看看 LLM 想幹什麼。

## 查詢結果是空的

依序檢查：

```text
1. Intent 判斷對不對？（看 data.intent）
2. 參數抽對了嗎？（看 data.extracted_params）
3. 學號存在嗎？（python check_db.py）
4. seed 資料裡真的有這筆嗎？
5. 直接拿 data.sql 去 sqlite3 裡跑跑看
```

`data.sql` 和 `data.sql_params` 就是實際執行的 SQL，可以直接複製出來 Debug。

---

# 35. 開發測試問題

交接前至少測這幾題：

### 學分

```text
我修了多少學分？
```

### 必修 / 選修

```text
我必修和選修各修了幾學分？
```

### 這學期

```text
我這學期修什麼？
```

### 課表

```text
我星期一有什麼課？
```

### 成績

```text
我資料結構考幾分？
```

### 不及格

```text
我有哪些科目不及格？
```

### 平均

```text
我的平均成績是多少？
```

### 畢業進度

```text
我還差多少學分才能畢業？
```

### 證照

```text
我考到哪些證照？
```

如果以上問題皆能正常：

```text
Intent Router
Parameter Extraction
SQL Template
SQL Guard
Formatter
Response
```

即可視為 SQL Agent v1.0 基本測試成功。

---

# 36. SQL Agent v1.0 功能

目前完成：

```text
SQLite Schema                       ✅
測試資料 Seed（5 位學生 / 63 門課）   ✅
四種課程類型分開計算                  ✅
Intent Router（11 種）               ✅
Parameter Extraction                ✅
學號 / 學期 / 課程名 / 星期 / 狀態    ✅
安全 SQL 模板                        ✅
參數化查詢                           ✅
SQL Guard（防注入）                  ✅
唯讀資料庫連線                       ✅
LLM Fallback（已實測）               ✅
  ├ 領域知識 Prompt                  ✅
  ├ SQLite 方言限制                  ✅
  └ LIMIT offset,count 防護          ✅
.env 讀取（零依賴）                  ✅
中文摘要 Formatter                   ✅
畢業進度計算                         ✅
學分加權平均                         ✅
FastAPI                             ✅
Health Check                        ✅
Intent 清單 API                      ✅
Request Validation                  ✅
固定 Response Schema                 ✅
Swagger                             ✅
單元測試（96 項）                     ✅
```

---

# 37. v1.0 後續可以研究的方向

```text
真實學校資料庫串接（目前是假資料）
更多 Intent（抵免、雙主修、輔系）
多輪對話（記住上一次問的學期）
Text-to-SQL 模型比較（GPT / Qwen / SQLCoder）
  → 目前只測過 qwen2.5:7b，可以再比較 3b / 14b / GPT-4o-mini
擴大 LLM 測試題庫（目前只有 4 題，樣本太小）
自動化 LLM 迴歸測試（每次改 Prompt 就重跑）
規則模板 vs LLM 的正確率比較實驗
查詢結果快取
使用者權限管理（教師可以查全班）
```

---

# 38. SQL Agent 評估

後續專題可以建立測試集：

```text
Query
Expected SQL / Expected Result
```

並計算：

```text
Intent Accuracy         意圖分類正確率
Parameter F1            參數抽取正確率
Execution Accuracy      SQL 執行結果正確率
Exact Match             SQL 完全一致率
```

比較：

```text
純規則模板

vs

純 LLM

vs

規則 + LLM Fallback（本專案）
```

這可以成為專題「Text-to-SQL 正確率與安全性」的重要實驗。

---

# 39. 組員第一次取得完整專案

```bash
conda create -n sql-agent python=3.12

conda activate sql-agent

python -m pip install -r requirements.txt

python init_db.py

python check_db.py

python -m pytest test/ -v

python -m uvicorn api:app --reload --port 8001
```

瀏覽器：

```text
http://127.0.0.1:8001/docs
```

---

# 40. API Contract

SQL Agent v1.0 對外契約：

```text
GET  /health

GET  /intents

POST /sql/query
```

`POST /sql/query` Request：

```json
{
  "query": "string",
  "student_id": "string 或 null",
  "use_llm": true,
  "max_rows": 100
}
```

成功 Response：

```json
{
  "success": true,
  "data": {
    "query": "string",
    "intent": "string",
    "mode": "string",
    "student_id": "string 或 null",
    "extracted_params": {},
    "sql": "string 或 null",
    "sql_params": [],
    "columns": [],
    "row_count": 0,
    "results": [],
    "summary": "string",
    "warning": "string 或 null"
  }
}
```

**v1.0 開始後，請避免隨意修改 Request / Response 欄位名稱。**

內部的 Intent 分類、SQL 模板、LLM Prompt 都可以持續修改，但 API Contract 應盡量保持相容。

---

# 41. 版本

```text
SQL Agent v1.0.0
```

狀態：

```text
可供 APP / Agent 串接測試
```

---

# 42. 開發原則

本專案採：

```text
Interface 與 Implementation 分離
```

也就是：

```text
API Contract
盡量固定

Text-to-SQL 做法
可以持續升級
```

例如未來：

```text
SQLite
↓
MySQL / PostgreSQL

規則模板
↓
Fine-tuned Text-to-SQL 模型

假資料
↓
真實校務資料庫
```

APP 仍然使用：

```text
POST /sql/query
```

不需要跟著修改。

這能讓：

```text
Retrieval
SQL
Web
Graph
APP
```

五個部分平行開發。
