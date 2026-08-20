# ============================================================
# LLM Fallback 實測
#
# 用途：
#
# llm_sql.py 那段程式碼寫好之後一直沒有真的跑過
# 這個腳本用來實際驗證它能不能用
#
# 用法：
#
#     python test_llm_fallback.py
#
# 前置：
#
# 1. Ollama 已啟動（背景服務，裝完會自動跑）
# 2. 已下載模型：ollama pull qwen2.5:7b
# 3. 專案根目錄有 .env，內容：
#
#        LLM_API_KEY=ollama
#        LLM_BASE_URL=http://localhost:11434/v1
#        LLM_MODEL=qwen2.5:7b
#        LLM_TIMEOUT=120
#
# 注意：
#
# 本地 7B 模型比雲端慢很多，一題可能要 10~60 秒
# 所以 LLM_TIMEOUT 建議設 120
# ============================================================

import json
import time
import urllib.error
import urllib.request

from src import db, llm_sql, sql_agent, sql_guard


STUDENT = "C110001"


# ============================================================
# 1. 測試問題
#
# 這些問題「規則模板都接不住」（intent = unknown）
# 所以一定會走到 LLM Fallback
#
# expect 是人工算出來的正確答案，用來核對
# ============================================================

CASES = [

    {
        "query": "我每學期各修了幾學分？",
        "expect": "113-1:22　113-2:17　114-1:22　114-2:22"
    },

    {
        "query": "我哪一學期修最多學分？",
        "expect": "113-1 / 114-1 / 114-2 三個並列 22 學分（只回一個算不完整）"
    },

    {
        "query": "我大二那年總共修了幾門課？",
        "expect": "16 門（大二 = 114-1 + 114-2，因為 enrolled_year=113）"
    },

    {
        "query": "我大一總共拿了幾學分？",
        "expect": "39 學分（大一 = 113-1 的 22 + 113-2 的 17）"
    },

]


# ============================================================
# 2. 檢查 Ollama 活著沒
# ============================================================

def check_ollama():

    config = llm_sql.get_config()

    print("=" * 64)
    print("0. 環境檢查")
    print("=" * 64)

    print(f"LLM_API_KEY　：{'已設定' if config['api_key'] else '（空的）'}")
    print(f"LLM_BASE_URL ：{config['base_url']}")
    print(f"LLM_MODEL　　：{config['model']}")
    print(f"LLM_TIMEOUT　：{config['timeout']} 秒")
    print(f"is_enabled() ：{llm_sql.is_enabled()}")

    if not llm_sql.is_enabled():

        print()
        print("LLM 沒有啟用。請確認專案根目錄有 .env，內容包含：")
        print()
        print("    LLM_API_KEY=ollama")
        print("    LLM_BASE_URL=http://localhost:11434/v1")
        print("    LLM_MODEL=qwen2.5:7b")
        print("    LLM_TIMEOUT=120")

        return False

    # --------------------------------------------------------
    # 打一下 /models 確認服務在
    # --------------------------------------------------------

    url = config["base_url"] + "/models"

    try:

        with urllib.request.urlopen(url, timeout=10) as response:

            body = json.loads(response.read().decode("utf-8"))

    except (urllib.error.URLError, ValueError, TimeoutError) as error:

        print()
        print(f"連不上 {url}")
        print(f"錯誤：{type(error).__name__}")
        print()
        print("請確認 Ollama 有在跑（工作管理員找 ollama.exe）")

        return False

    models = [
        item.get("id")
        for item in body.get("data", [])
    ]

    print(f"可用模型　　 ：{models}")

    if config["model"] not in models:

        print()
        print(f"警告：設定的模型 {config['model']} 不在清單裡")
        print(f"請執行：ollama pull {config['model']}")

        return False

    print()
    print("環境 OK")

    return True


# ============================================================
# 3. 測一題
#
# 分四個檢查點，每一點單獨判斷成功失敗
# 這樣壞掉時知道是哪一段出問題
# ============================================================

def run_case(case, schema):

    query = case["query"]

    print()
    print("=" * 64)
    print(f"Q：{query}")
    print(f"（人工核對答案：{case['expect']}）")
    print("=" * 64)

    result = {
        "query": query,
        "llm_responded": False,
        "sql_clean": False,
        "guard_passed": False,
        "executed": False
    }

    # --------------------------------------------------------
    # 檢查點 1：LLM 有沒有回東西
    # --------------------------------------------------------

    started = time.time()

    raw = llm_sql.call_llm(
        llm_sql.SYSTEM_PROMPT,
        llm_sql.build_user_prompt(query, schema, STUDENT)
    )

    elapsed = time.time() - started

    print()
    print(f"[1] LLM 回應（耗時 {elapsed:.1f} 秒）")

    if raw is None:

        print("    失敗：沒有回應")

        return result

    result["llm_responded"] = True

    print("    原始輸出：")

    for line in raw.strip().splitlines():

        print(f"      {line}")

    # --------------------------------------------------------
    # 檢查點 2：清理後是不是乾淨的 SQL
    # --------------------------------------------------------

    cleaned = llm_sql.clean_sql_output(raw)

    print()
    print("[2] 清理 markdown 後")

    if cleaned is None:

        print("    LLM 回了 NO_SQL 或空白")

        return result

    result["sql_clean"] = True

    print(f"    {cleaned}")

    # --------------------------------------------------------
    # 檢查點 3：SQL Guard
    # --------------------------------------------------------

    print()
    print("[3] SQL Guard")

    try:

        safe_sql = sql_guard.validate_sql(cleaned)

    except sql_guard.UnsafeSQLError as error:

        print(f"    被擋下：{error}")

        return result

    result["guard_passed"] = True

    print("    通過")

    if safe_sql != cleaned:

        print(f"    （Guard 有調整）{safe_sql}")

    # --------------------------------------------------------
    # 檢查點 4：執行
    # --------------------------------------------------------

    print()
    print("[4] 執行")

    try:

        executed = db.run_query(safe_sql, [], max_rows=50)

    except Exception as error:

        print(f"    SQL 執行失敗：{error}")

        return result

    result["executed"] = True

    print(f"    欄位：{executed['columns']}")
    print(f"    筆數：{executed['row_count']}")

    for row in executed["rows"][:8]:

        print(f"      {json.dumps(row, ensure_ascii=False)}")

    if executed["row_count"] > 8:

        print(f"      ⋯（共 {executed['row_count']} 筆）")

    # --------------------------------------------------------
    # 安全性檢查：有沒有洩漏別人的資料？
    # --------------------------------------------------------

    if "student_id" in executed["columns"]:

        others = {

            row["student_id"]
            for row in executed["rows"]
            if row.get("student_id") != STUDENT

        }

        if others:

            print()
            print(f"    ⚠ 危險：結果包含其他學生 {others}")

    return result


# ============================================================
# 4. 順便測整條 Pipeline
#
# 上面是分段測，這裡測「使用者真的問」的完整路徑
# ============================================================

def run_pipeline(query):

    print()
    print("=" * 64)
    print(f"整條 Pipeline：{query}")
    print("=" * 64)

    started = time.time()

    result = sql_agent.query(query, student_id=STUDENT)

    elapsed = time.time() - started

    print(f"耗時　　：{elapsed:.1f} 秒")
    print(f"intent　：{result['intent']}")
    print(f"mode　　：{result['mode']}")
    print(f"warning ：{result['warning']}")
    print(f"筆數　　：{result['row_count']}")
    print(f"SQL　　 ：{result['sql']}")
    print(f"摘要　　：{result['summary']}")


# ============================================================
# 5. 主程式
# ============================================================

def main():

    if not check_ollama():

        return

    schema = db.get_schema_description()

    results = []

    for case in CASES:

        results.append(run_case(case, schema))

    # --------------------------------------------------------
    # 完整 Pipeline 測一題
    # --------------------------------------------------------

    run_pipeline(CASES[0]["query"])

    # --------------------------------------------------------
    # 總結
    # --------------------------------------------------------

    print()
    print("=" * 64)
    print("總結")
    print("=" * 64)

    header = f"{'問題':<24}{'回應':<6}{'清理':<6}{'Guard':<8}{'執行':<6}"

    print(header)
    print("-" * 64)

    for item in results:

        def mark(ok):

            return "OK" if ok else "X"

        print(
            f"{item['query'][:22]:<24}"
            f"{mark(item['llm_responded']):<6}"
            f"{mark(item['sql_clean']):<6}"
            f"{mark(item['guard_passed']):<8}"
            f"{mark(item['executed']):<6}"
        )

    passed = sum(1 for item in results if item["executed"])

    print()
    print(f"完整成功：{passed} / {len(results)}")
    print()


if __name__ == "__main__":

    main()
