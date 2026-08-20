# ============================================================
# .env 讀取
#
# 功能：
# 把專案根目錄的 .env 檔讀進環境變數
#
# 為什麼不用 python-dotenv？
#
# 這個功能只要十幾行就能寫完，
# 而本專案的原則是盡量少一個安裝步驟
#
# 組員 clone 下來只要：
#
#     複製 .env.example → 改名成 .env → 填內容
#
# 不用再 pip install 任何東西
#
#
# 規則：
#
# 1. 已經存在的環境變數「不會」被覆蓋
#    （手動 set 的優先權高於 .env）
#
# 2. 找不到 .env 不會報錯，直接跳過
#
# 3. 支援 # 開頭的註解和空行
# ============================================================

import os

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent

ENV_PATH = PROJECT_ROOT / ".env"


# ============================================================
# 1. 解析一行
#
# 回傳 (key, value) 或 None
# ============================================================

def parse_line(line):

    line = line.strip()

    # --------------------------------------------------------
    # 空行、註解
    # --------------------------------------------------------

    if not line or line.startswith("#"):

        return None

    # --------------------------------------------------------
    # 有些人會寫 export KEY=VALUE
    # --------------------------------------------------------

    if line.startswith("export "):

        line = line[len("export "):].strip()

    if "=" not in line:

        return None

    key, value = line.split("=", 1)

    key = key.strip()

    value = value.strip()

    if not key:

        return None

    # --------------------------------------------------------
    # 去掉包住值的引號
    #
    # LLM_MODEL="qwen2.5:7b"  →  qwen2.5:7b
    # --------------------------------------------------------

    if len(value) >= 2:

        if value[0] == value[-1] and value[0] in ("'", '"'):

            value = value[1:-1]

    return key, value


# ============================================================
# 2. 載入
#
# 回傳這次實際設定了哪些 key（方便 Debug）
# ============================================================

def load_env(path=None, override=False):

    if path is None:

        path = ENV_PATH

    path = Path(path)

    if not path.exists():

        return []

    loaded = []

    try:

        content = path.read_text(encoding="utf-8")

    except OSError:

        return []

    for line in content.splitlines():

        parsed = parse_line(line)

        if parsed is None:

            continue

        key, value = parsed

        # ----------------------------------------------------
        # 手動 set 的環境變數優先
        # ----------------------------------------------------

        if key in os.environ and not override:

            continue

        os.environ[key] = value

        loaded.append(key)

    return loaded
