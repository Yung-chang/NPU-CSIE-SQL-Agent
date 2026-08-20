# ============================================================
# 建立資料庫
#
# 用法：
#
#     python init_db.py
#
# 重建（會刪掉舊的 npu_csie.db）：
#
#     python init_db.py --force
# ============================================================

import sys

from src.db import init_database, get_db_path


def main():

    force = "--force" in sys.argv

    no_seed = "--no-seed" in sys.argv

    print("=" * 60)
    print("NPU CSIE SQL Agent - 建立資料庫")
    print("=" * 60)

    print(f"目標路徑：{get_db_path()}")

    try:

        path = init_database(
            with_seed=not no_seed,
            force=force
        )

    except FileExistsError as error:

        print()
        print(error)
        print()
        print("若要重建，請執行：python init_db.py --force")

        sys.exit(1)

    print()
    print(f"建立完成：{path}")
    print()
    print("接著可以執行：")
    print("    python check_db.py")
    print("    python main.py")


if __name__ == "__main__":

    main()
