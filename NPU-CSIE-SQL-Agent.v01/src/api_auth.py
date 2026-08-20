# ============================================================
# API Key 驗證
#
# 功能：
# 讓外部（組員的 APP、Main Router）呼叫本服務時，
# 必須帶上一組事先講好的 API Key
#
#
# 為什麼需要？
#
# SQL Agent 查的是「學生個人成績」，
# 服務一旦用 --host 0.0.0.0 開在區網上，
# 同一個網段的任何人都能直接打 /sql/query
#
# 加一層 Key，至少要知道 Key 才叫得動
#
#
# 重要觀念：
#
# API Key 只證明「這個呼叫端是我們自己人」
# 它「不能」取代 student_id 的身分隔離
#
#     API Key    → 你是我們的 APP 嗎？
#     student_id → 你是哪一個學生？
#
# 兩個是不同層級的東西，都要有
#
#
# 設定方式（.env）：
#
#     SQL_AGENT_API_KEY=你的Key
#
# 也可以用逗號分隔，一人發一把，方便之後單獨換掉：
#
#     SQL_AGENT_API_KEY=app-的Key,router-的Key
#
# 沒有設定 SQL_AGENT_API_KEY 時，驗證會「整個關閉」，
# 行為和加這個功能之前完全一樣（方便自己本機測試）
#
#
# 呼叫端兩種帶法都可以：
#
#     X-API-Key: 你的Key
#     Authorization: Bearer 你的Key
# ============================================================

import os
import secrets

from fastapi import Header
from fastapi import HTTPException
from fastapi import Security

from fastapi.security import APIKeyHeader

from src.env_loader import load_env


# ============================================================
# 0. 載入 .env
#
# 在 import 時就做，呼叫端不用記得要先載入
# ============================================================

load_env()


ENV_NAME = "SQL_AGENT_API_KEY"

HEADER_NAME = "X-API-Key"


# ============================================================
# 1. 讀出設定的 Key
#
# 回傳 list，因為允許逗號分隔多把
# ============================================================

def get_api_keys():

    raw = os.getenv(ENV_NAME, "")

    keys = []

    for part in raw.split(","):

        part = part.strip()

        if part:

            keys.append(part)

    return keys


# ============================================================
# 2. 是否啟用驗證
#
# 沒設定 → 不驗證
# ============================================================

def is_enabled():

    return bool(get_api_keys())


# ============================================================
# 3. 比對
#
# 用 secrets.compare_digest 而不是 ==
#
# 目的是避免「時間差攻擊」：
# == 比到第一個不一樣的字元就回傳，
# 攻擊者可以從回應時間猜出前幾個字元
# ============================================================

def is_valid_key(candidate):

    if not candidate:

        return False

    for key in get_api_keys():

        if secrets.compare_digest(candidate, key):

            return True

    return False


# ============================================================
# 4. 從 Authorization 取出 Key
#
#     Authorization: Bearer abc123   →   abc123
#
# 不是 Bearer 開頭就回 None
# ============================================================

def parse_bearer(authorization):

    if not authorization:

        return None

    parts = authorization.split(None, 1)

    if len(parts) != 2:

        return None

    scheme, value = parts

    if scheme.lower() != "bearer":

        return None

    value = value.strip()

    return value or None


# ============================================================
# 5. 遮罩
#
# 要印出來看的時候用，不要把整把 Key 印在畫面上
#
#     abcd1234efgh   →   abcd...efgh
# ============================================================

def mask_key(key):

    if not key:

        return ""

    if len(key) <= 8:

        return "*" * len(key)

    return f"{key[:4]}...{key[-4:]}"


# ============================================================
# 6. FastAPI Dependency
#
# 用法：
#
#     @app.post("/sql/query", dependencies=[Depends(require_api_key)])
#
# 宣告成 Security(APIKeyHeader(...)) 是為了讓 /docs
# 右上角出現 Authorize 按鈕，組員可以直接在網頁上測
#
# auto_error=False：
# 沒帶 header 時不要讓 FastAPI 自己噴錯，
# 我們要自己判斷（因為還有 Bearer 那條路）
# ============================================================

api_key_header = APIKeyHeader(
    name=HEADER_NAME,
    auto_error=False,
    description="服務端設定的 API Key。也可以改用 Authorization: Bearer <key>。"
)


def require_api_key(
    x_api_key: str | None = Security(api_key_header),
    authorization: str | None = Header(default=None)
):

    # --------------------------------------------------------
    # 沒設定 Key → 直接放行
    #
    # 這樣自己本機開發不用每次都帶 header
    # --------------------------------------------------------

    if not is_enabled():

        return None

    # --------------------------------------------------------
    # 兩種帶法擇一
    # --------------------------------------------------------

    candidate = None

    if x_api_key:

        candidate = x_api_key.strip()

    if not candidate:

        candidate = parse_bearer(authorization)

    # --------------------------------------------------------
    # 完全沒帶
    # --------------------------------------------------------

    if not candidate:

        raise HTTPException(
            status_code=401,
            detail=(
                f"缺少 API Key。"
                f"請在 Header 帶 {HEADER_NAME}，"
                f"或 Authorization: Bearer <key>。"
            ),
            headers={"WWW-Authenticate": "Bearer"}
        )

    # --------------------------------------------------------
    # 帶了但不對
    # --------------------------------------------------------

    if not is_valid_key(candidate):

        raise HTTPException(
            status_code=401,
            detail="API Key 不正確。",
            headers={"WWW-Authenticate": "Bearer"}
        )

    return candidate
