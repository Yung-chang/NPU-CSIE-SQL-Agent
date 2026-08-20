# ============================================================
# Command Line 測試
#
# 用法：
#
#     python main.py
#
# 不用啟動 API，直接在 Terminal 測 SQL Agent
# ============================================================

import json

from src.sql_agent import query as run_sql_agent
from src import llm_sql


DEFAULT_STUDENT_ID = "C110001"


EXAMPLES = [
    "我修了多少學分？",
    "我這學期修哪些課？",
    "我的課表星期一有什麼課？",
    "我有哪些不及格的科目？",
    "我還差多少學分才能畢業？",
    "我的平均成績是多少？",
    "我考到哪些證照？",
    "我資料結構考幾分？",
]


def print_result(result):

    print()
    print("-" * 60)
    print(f"Intent　　：{result['intent']}")
    print(f"Mode　　　：{result['mode']}")
    print(f"學號　　　：{result['student_id']}")
    print(f"抽出參數　：{json.dumps(result['extracted_params'], ensure_ascii=False)}")
    print(f"筆數　　　：{result['row_count']}")

    if result["warning"]:

        print(f"Warning　 ：{result['warning']}")

    print()
    print("SQL：")
    print(result["sql"])
    print()
    print("摘要：")
    print(result["summary"])
    print("-" * 60)


def main():

    print("=" * 60)
    print("NPU CSIE SQL Agent - Command Line 測試")
    print("=" * 60)

    print(f"LLM Fallback：{'啟用' if llm_sql.is_enabled() else '未啟用（只用規則模板）'}")

    print()
    print("可以試試看這些問題：")

    for example in EXAMPLES:

        print(f"  - {example}")

    print()

    student_id = input(
        f"請輸入學號（直接 Enter 使用 {DEFAULT_STUDENT_ID}）："
    ).strip()

    if not student_id:

        student_id = DEFAULT_STUDENT_ID

    print()
    print("輸入 exit 或 quit 離開")

    while True:

        print()

        user_query = input("請輸入你想查詢的問題：").strip()

        if user_query.lower() in ("exit", "quit", "q"):

            break

        if not user_query:

            continue

        result = run_sql_agent(
            query=user_query,
            student_id=student_id
        )

        print_result(result)


if __name__ == "__main__":

    main()
