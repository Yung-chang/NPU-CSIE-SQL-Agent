# ============================================================
# 誰可以打 /sql/query，以及這次查詢是「誰」在問
#
# 為什麼要有這個檔案？
#
# 因為 /sql/query 有兩種呼叫端，兩種身分完全不同：
#
#     1. 組員的 App（瀏覽器）
#        直接連過來，帶「登入 token」
#        → student_id 由 token 換出來，前端偽造不了
#
#     2. Main Router（後端服務）
#        帶「API Key」
#        → student_id 由 body 傳入（Router 自己已經驗過了）
#
# 這裡把兩種都接住，回傳一個統一的結果，
# api.py 就不用寫一堆 if
#
#
# 回傳：
#
#     {
#         "mode": "user" | "service" | "open",
#         "student_id": "C110001" 或 None,
#         "account": {...} 或 None
#     }
#
#     user     使用者帶 token 進來 → student_id 一律以 token 為準
#     service  服務帶 API Key 進來 → student_id 用 body 的
#     open     沒設 API Key 的本機開發模式 → student_id 用 body 的
#
#
# 重要觀念：
#
# 帶 token 的時候，body 裡的 student_id 會被「無條件蓋掉」
#
# 因為 body 是前端說了算：
#
#     {"query": "我的成績", "student_id": "C110002"}
#
# 隨便改一個學號就看得到別人的成績
#
# token 是我們自己發的、存在資料庫、會過期、可以撤銷，
# 所以 student_id 一定要由 token 換出來
# ============================================================

from fastapi import HTTPException
from fastapi import Security

from fastapi.security import HTTPAuthorizationCredentials

from src import api_auth
from src import auth
from src.auth_api import bearer_scheme


# ============================================================
# 1. 錯誤訊息
#
# 統一在這裡，方便之後要改文字
# ============================================================

def unauthorized(code, message):

    return HTTPException(
        status_code=401,
        detail={
            "code": code,
            "message": message
        },
        headers={"WWW-Authenticate": "Bearer"}
    )


# ============================================================
# 2. 主要的 Dependency
#
# 用法：
#
#     @app.post("/sql/query")
#     def sql_query_api(
#         request: SQLQueryRequest,
#         access: dict = Depends(resolve_access)
#     ):
#
# 宣告成 Security(...) 是為了讓 /docs 右上角的 Authorize
# 兩格（APIKeyHeader / HTTPBearer）都會套用到這支
# ============================================================

def resolve_access(
    x_api_key: str | None = Security(api_auth.api_key_header),
    credentials: HTTPAuthorizationCredentials | None = Security(bearer_scheme)
):

    key_required = api_auth.is_enabled()

    bearer = None

    if credentials and credentials.credentials:

        bearer = credentials.credentials.strip()

    # --------------------------------------------------------
    # 情況 1：有帶 Authorization: Bearer xxx
    #
    # 這一串可能是「API Key」也可能是「使用者 token」，
    # 先當 Key 試，不是的話再當 token 試
    # --------------------------------------------------------

    if bearer:

        if key_required and api_auth.is_valid_key(bearer):

            return {
                "mode": "service",
                "student_id": None,
                "account": None
            }

        account = auth.verify_token(bearer)

        if account:

            return {
                "mode": "user",
                "student_id": account["student_id"],
                "account": account
            }

        raise unauthorized(
            "invalid_token",
            "登入已失效或 token 不正確，請重新登入。"
            "（如果你要帶的是服務用的 API Key，請改用 X-API-Key）"
        )

    # --------------------------------------------------------
    # 情況 2：有帶 X-API-Key
    # --------------------------------------------------------

    if x_api_key:

        if not key_required:

            # 伺服器根本沒設 Key，帶了也不用擋

            return {
                "mode": "open",
                "student_id": None,
                "account": None
            }

        if api_auth.is_valid_key(x_api_key.strip()):

            return {
                "mode": "service",
                "student_id": None,
                "account": None
            }

        raise unauthorized(
            "invalid_api_key",
            "API Key 不正確。"
        )

    # --------------------------------------------------------
    # 情況 3：什麼都沒帶
    #
    # 沒設 API Key → 放行（本機開發用，行為和以前一樣）
    # 有設 API Key → 擋下來
    # --------------------------------------------------------

    if not key_required:

        return {
            "mode": "open",
            "student_id": None,
            "account": None
        }

    raise unauthorized(
        "unauthorized",
        "請先登入（Authorization: Bearer <token>），"
        "或帶服務用的 API Key（X-API-Key）。"
    )
