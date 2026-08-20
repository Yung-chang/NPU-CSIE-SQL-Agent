# ============================================================
# 建立登入帳號
#
# 用法：
#
#     python init_auth.py
#
#         建表 + 幫 students 表裡「還沒有帳號」的學生各開一組帳號
#         帳號 = 學號，預設密碼 = 學號（例如 C110001 / C110001）
#
#     python init_auth.py --password np123456
#
#         指定統一的預設密碼
#
#     python init_auth.py --reset
#
#         已經有帳號的也一併把密碼重設回預設值
#         （Demo 前忘記密碼時用這個，會踢掉所有登入狀態）
#
#     python init_auth.py --list
#
#         只列出目前有哪些帳號，不做任何修改
#
#
# 注意：
#
# init_db.py --force 會整個重建 npu_csie.db，
# accounts / sessions 也會一起不見
#
# 所以順序是：
#
#     python init_db.py --force
#     python init_auth.py
#
#
# 這些是專題用的測試帳號，密碼很好猜是刻意的，
# 不要拿這組設定去放真實資料
# ============================================================

import sys

from src import auth
from src.db import get_connection
from src.db import get_db_path


# ============================================================
# 1. 取得參數
# ============================================================

def get_option(name, default=None):

    # --------------------------------------------------------
    #     --password np123456   →   np123456
    # --------------------------------------------------------

    flag = f"--{name}"

    if flag in sys.argv:

        index = sys.argv.index(flag)

        if index + 1 < len(sys.argv):

            value = sys.argv[index + 1]

            if not value.startswith("--"):

                return value

    return default


# ============================================================
# 2. 列出所有學生
# ============================================================

def list_students():

    connection = get_connection(readonly=True)

    try:

        cursor = connection.execute(
            "SELECT student_id, name FROM students ORDER BY student_id"
        )

        return [dict(row) for row in cursor.fetchall()]

    finally:

        connection.close()


# ============================================================
# 3. 列出所有帳號
# ============================================================

def list_accounts():

    auth.ensure_tables()

    connection = get_connection(readonly=True)

    try:

        cursor = connection.execute(
            "SELECT username, student_id, display_name, role, "
            "is_active, last_login_at "
            "FROM accounts ORDER BY student_id"
        )

        return [dict(row) for row in cursor.fetchall()]

    finally:

        connection.close()


def print_accounts():

    accounts = list_accounts()

    if not accounts:

        print("目前沒有任何帳號")

        return

    print(f"{'帳號':<12}{'學號':<12}{'姓名':<10}{'狀態':<8}最後登入")

    print("-" * 60)

    for account in accounts:

        status = "啟用" if account["is_active"] else "停用"

        last = account["last_login_at"] or "－"

        print(
            f"{account['username']:<12}"
            f"{account['student_id']:<12}"
            f"{str(account['display_name'] or ''):<10}"
            f"{status:<8}"
            f"{last}"
        )


# ============================================================
# 4. 主流程
# ============================================================

def main():

    print("=" * 60)
    print("NPU CSIE SQL Agent - 建立登入帳號")
    print("=" * 60)

    print(f"資料庫：{get_db_path()}")

    print()

    # --------------------------------------------------------
    # 只列出
    # --------------------------------------------------------

    if "--list" in sys.argv:

        print_accounts()

        return

    # --------------------------------------------------------
    # 建表
    # --------------------------------------------------------

    try:

        auth.ensure_tables()

    except auth.AuthError as error:

        print(error.message)

        sys.exit(1)

    print("accounts / sessions 資料表已就緒")

    print()

    # --------------------------------------------------------
    # 預設密碼
    #
    # 沒指定就用「學號本身」當密碼，
    # 這樣 Demo 的時候不用另外背一組
    # --------------------------------------------------------

    shared_password = get_option("password")

    reset = "--reset" in sys.argv

    students = list_students()

    if not students:

        print("students 表是空的，請先執行：python init_db.py")

        sys.exit(1)

    created = 0

    updated = 0

    skipped = 0

    for student in students:

        student_id = student["student_id"]

        password = shared_password or student_id

        existing = auth.get_account_by_student_id(student_id)

        if existing is None:

            auth.register(
                student_id=student_id,
                password=password,
                username=student_id,
                display_name=student["name"]
            )

            print(f"  建立  {student_id}  密碼：{password}")

            created += 1

            continue

        if reset:

            auth.set_password(student_id, password)

            print(f"  重設  {student_id}  密碼：{password}")

            updated += 1

            continue

        skipped += 1

    print()

    print(
        f"完成：新增 {created} 筆，"
        f"重設 {updated} 筆，"
        f"略過 {skipped} 筆（已存在）"
    )

    if skipped and not reset:

        print()
        print("已存在的帳號沒有被動到。要一併重設密碼請加 --reset")

    print()

    print_accounts()

    print()

    print("接著可以執行：")
    print("    uvicorn api:app --reload")
    print("    開 http://127.0.0.1:8000/docs 測 /auth/login")


if __name__ == "__main__":

    main()
