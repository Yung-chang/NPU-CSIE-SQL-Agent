# ============================================================
# LLM SQL Fallback
#
# 功能：
# 當規則模板無法對應問題時，請 LLM 幫忙生成 SQL
#
# 重要觀念：
#
# LLM 生成的 SQL 「絕對不會」直接執行
#
# 一定會先經過 sql_guard.validate_sql()
#
# 流程：
#
# Query
#   ↓
# Schema + Prompt
#   ↓
# LLM
#   ↓
# SQL
#   ↓
# SQL Guard（只允許 SELECT、白名單資料表、自動補 LIMIT）
#   ↓
# 執行
#
# 沒有設定 API Key 時，這個模組會安靜地回 None
# SQL Agent 仍然可以只靠規則模板運作
# ============================================================

import json
import os
import re
import urllib.error
import urllib.request

from src.env_loader import load_env


# ============================================================
# 0. 載入 .env
#
# 在 import 時就做，這樣呼叫端不用記得要先載入
#
# 找不到 .env 也不會出錯
# ============================================================

load_env()


# ============================================================
# 1. 設定
#
# 支援 OpenAI 相容 API（OpenAI / Groq / Ollama / vLLM ...）
#
# 環境變數：
#
# LLM_API_KEY       API Key
# LLM_BASE_URL      預設 https://api.openai.com/v1
# LLM_MODEL         預設 gpt-4o-mini
# LLM_TIMEOUT       預設 30 秒
# ============================================================

DEFAULT_BASE_URL = "https://api.openai.com/v1"

DEFAULT_MODEL = "gpt-4o-mini"

DEFAULT_TIMEOUT = 30


def get_config():

    return {

        "api_key": os.getenv("LLM_API_KEY", "").strip(),

        "base_url": os.getenv(
            "LLM_BASE_URL",
            DEFAULT_BASE_URL
        ).rstrip("/"),

        "model": os.getenv("LLM_MODEL", DEFAULT_MODEL),

        "timeout": int(
            os.getenv("LLM_TIMEOUT", str(DEFAULT_TIMEOUT))
        ),

    }


# ============================================================
# 2. 是否啟用
# ============================================================

def is_enabled():

    return bool(get_config()["api_key"])


# ============================================================
# 3. Prompt
# ============================================================

SYSTEM_PROMPT = """你是一個 SQLite SQL 產生器，服務對象是「國立澎湖科技大學資訊工程系」的學生個人資料查詢系統。

# 輸出格式規則（務必嚴格遵守）

1. 只輸出一句 SQL，不要輸出任何說明文字、不要用 markdown 程式碼區塊。
2. 只能使用 SELECT，禁止 INSERT / UPDATE / DELETE / DROP / ALTER / CREATE / PRAGMA / ATTACH。
3. 只能查詢下列資料表：students、courses、enrollments、graduation_requirements、student_certificates。
4. 不要寫註解，不要用分號分隔多個語句。
5. 一定要加上 LIMIT，且不要超過 200。
   只能寫「LIMIT 數字」這一種形式，例如 LIMIT 200。
   **絕對不可以**寫成 LIMIT 1, 200 這種兩個數字的形式，
   因為那在 SQLite 是「跳過 1 筆再取 200 筆」，會把答案的第一名弄丟。
6. 欄位請使用 AS 取一個易讀的英文別名。
7. 如果這個問題無法用上述資料表回答，只輸出：NO_SQL

# 安全規則

8. 如果有提供學號，請務必加上 WHERE 條件過濾該學號，不可以回傳其他學生的資料。

# 資料慣例

9. enrollments.status 的可能值為：通過、不及格、修習中、退選。
10. 計算「已修學分」時，只計算 status = '通過' 的課程。
11. courses.course_type 的可能值為：必修、選修、通識、共同必修。
    「必修」「選修」指的是資工系的專業科目。
    國文、英文、體育、服務教育屬於「共同必修」，不是「必修」。

12. 非常重要：使用者只說「學分」而沒有特別指定類型時，
    代表「全部四種類型的總和」，**不可以**自己加上 course_type 的過濾條件。

        「我大一拿了幾學分？」      → 四種類型全部加總
        「我修了多少學分？」        → 四種類型全部加總
        「我必修修了幾學分？」      → 這時才加 course_type = '必修'
        「我通識修了幾學分？」      → 這時才加 course_type = '通識'

    寧可多算也不要少算。使用者沒問的條件就不要加。

# SQLite 語法限制

13. 這是 SQLite，不是 MySQL。以下函式**不可以使用**：

        CONCAT()    → 請改用 || 運算子
        IFNULL 以外的 MySQL 專用函式
        DATE_FORMAT()、NOW()、YEAR()

    字串相接的正確寫法：

        'A' || 'B'                    ← 正確
        CONCAT('A', 'B')              ← 錯誤，舊版 SQLite 沒有這個函式

    比較學年度時，直接用數字比較，不要組字串：

        CAST(SUBSTR(e.semester, 1, 3) AS INTEGER) = 114        ← 建議
        e.semester LIKE CONCAT('%', ..., '-%')                 ← 不要這樣寫

# 學期編號（很重要，不要用猜的）

14. semester 的格式是「學年度-學期」，例如：
        113-1  代表 113 學年度上學期
        113-2  代表 113 學年度下學期

15. 「大一、大二、大三、大四」不是直接寫在資料裡的，
    必須用 students.enrolled_year（入學學年度）推算：

        大一上 = enrolled_year + 0 學年度，第 1 學期
        大一下 = enrolled_year + 0 學年度，第 2 學期
        大二上 = enrolled_year + 1 學年度，第 1 學期
        大二下 = enrolled_year + 1 學年度，第 2 學期
        大三上 = enrolled_year + 2 學年度，第 1 學期
        大四上 = enrolled_year + 3 學年度，第 1 學期

    例如 enrolled_year = '113' 的學生：
        大一 → 113-1、113-2
        大二 → 114-1、114-2
        大三 → 115-1、115-2

16. 遇到「大幾」的問題，一定要 JOIN students 表取得 enrolled_year 來計算，
    絕對不要憑空猜測學年度數字。
    enrolled_year 是 TEXT，計算時要用 CAST(s.enrolled_year AS INTEGER)。

# 範例

問題：我大二那年總共修了幾門課？（學號 C110001）

正確做法：

SELECT COUNT(*) AS course_count
FROM enrollments AS e
JOIN students AS s ON e.student_id = s.student_id
WHERE e.student_id = 'C110001'
  AND e.status = '通過'
  AND CAST(SUBSTR(e.semester, 1, 3) AS INTEGER) = CAST(s.enrolled_year AS INTEGER) + 1
LIMIT 200

# 並列的處理

17. 問「最多 / 最高 / 最少」時，可能有並列的情況。

    正確做法：ORDER BY 排序後，用 LIMIT 200 把結果全部列出來，
    讓使用者自己看得到並列。

        ORDER BY total_credits DESC
        LIMIT 200                      ← 正確

        ORDER BY total_credits DESC
        LIMIT 1                        ← 不好，看不到並列

        ORDER BY total_credits DESC
        LIMIT 1, 200                   ← 嚴重錯誤，會跳過第一名
"""


def build_user_prompt(query, schema, student_id=None):

    parts = []

    parts.append("資料庫 Schema：\n")

    parts.append(schema)

    if student_id:

        parts.append(
            f"\n目前使用者的學號是：{student_id}\n"
            f"請務必在 WHERE 條件中過濾這個學號。\n"
        )

    parts.append(f"\n使用者問題：{query}\n")

    parts.append("\n請輸出對應的 SQLite SELECT 語句：")

    return "".join(parts)


# ============================================================
# 4. 呼叫 LLM
#
# 這裡刻意只用標準函式庫的 urllib
# 不額外依賴 openai 套件，減少組員安裝負擔
# ============================================================

def call_llm(system_prompt, user_prompt):

    config = get_config()

    if not config["api_key"]:

        return None

    url = f"{config['base_url']}/chat/completions"

    payload = {

        "model": config["model"],

        "messages": [
            {
                "role": "system",
                "content": system_prompt
            },
            {
                "role": "user",
                "content": user_prompt
            }
        ],

        "temperature": 0

    }

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {config['api_key']}"
        },
        method="POST"
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=config["timeout"]
        ) as response:

            body = json.loads(
                response.read().decode("utf-8")
            )

        return body["choices"][0]["message"]["content"]

    except (urllib.error.URLError, KeyError, ValueError, TimeoutError):

        # --------------------------------------------------------
        # LLM 掛掉不應該讓整個 Agent 掛掉
        # --------------------------------------------------------

        return None


# ============================================================
# 5. 清理 LLM 輸出
#
# LLM 常常會回：
#
# ```sql
# SELECT ...
# ```
#
# 這裡把 markdown 拿掉
# ============================================================

def clean_sql_output(text):

    if not text:

        return None

    cleaned = text.strip()

    # --------------------------------------------------------
    # 去掉 markdown code block
    # --------------------------------------------------------

    fence = re.match(
        r"^```(?:sql)?\s*(.*?)\s*```$",
        cleaned,
        flags=re.DOTALL | re.IGNORECASE
    )

    if fence:

        cleaned = fence.group(1).strip()

    # --------------------------------------------------------
    # LLM 說沒辦法
    # --------------------------------------------------------

    if "NO_SQL" in cleaned.upper():

        return None

    if not cleaned:

        return None

    return cleaned


# ============================================================
# 6. 對外入口
#
# 回傳：
#
#     SQL 字串 或 None
#
# 注意：
# 這裡回傳的 SQL 還「沒有」通過 Guard
# 呼叫端必須自行呼叫 sql_guard.validate_sql()
# ============================================================

def generate_sql(query, schema, student_id=None):

    if not is_enabled():

        return None

    user_prompt = build_user_prompt(
        query,
        schema,
        student_id
    )

    raw = call_llm(
        SYSTEM_PROMPT,
        user_prompt
    )

    return clean_sql_output(raw)
