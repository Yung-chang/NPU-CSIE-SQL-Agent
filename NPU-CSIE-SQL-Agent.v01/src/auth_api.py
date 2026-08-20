# ============================================================
# 登入 API（/auth/*）
#
# 這裡只負責「HTTP 的部分」：
# 收參數、呼叫 src/auth.py、把結果包成固定格式
#
# 真正的邏輯都在 src/auth.py，
# 分開寫是為了讓 auth.py 可以被腳本和測試直接呼叫，
# 不用每次都開一個 HTTP Server
#
#
# 為什麼 /auth/* 不需要 SQL_AGENT_API_KEY？
#
# 因為這幾支是「瀏覽器直接打」的
#
# 前端是網頁，程式碼在使用者電腦上跑，
# 只要把 API Key 寫進前端，F12 就看得到，等於沒有保護
#
# 所以分工是這樣：
#
#     /auth/login    公開，用「帳號密碼」保護（前端直接打）
#     /auth/verify   要 API Key，給 Main Router 用（後端對後端）
#     /sql/query     要 API Key，前端不要直接打
#
# 前端要問問題時打 Main Router 的 /ask，
# 由 Main Router 拿著 API Key 去呼叫 SQL Agent，
# Key 永遠留在後端
# ============================================================

from typing import Any

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException

from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security import HTTPBearer

from pydantic import BaseModel, Field

from src import api_auth
from src import auth


router = APIRouter(
    prefix="/auth",
    tags=["auth"]
)


# ============================================================
# 1. 從 Authorization 取出使用者 Token
#
# auto_error=False：
# 沒帶的時候不要讓 FastAPI 自己噴 403，
# 我們要自己回一個看得懂的訊息
# ============================================================

bearer_scheme = HTTPBearer(
    auto_error=False,
    description="登入後拿到的 token，格式：Authorization: Bearer <token>"
)


def get_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)
):

    if credentials is None or not credentials.credentials:

        raise HTTPException(
            status_code=401,
            detail={
                "code": "missing_token",
                "message": "請先登入，並在 Header 帶 Authorization: Bearer <token>"
            }
        )

    return credentials.credentials


def get_current_account(token: str = Depends(get_token)):

    account = auth.verify_token(token)

    if account is None:

        raise HTTPException(
            status_code=401,
            detail={
                "code": "invalid_token",
                "message": "登入已失效或 token 不正確，請重新登入"
            }
        )

    return account


# ============================================================
# 2. 把 AuthError 轉成 HTTP 錯誤
#
# detail 固定是：
#
#     {"code": "...", "message": "..."}
#
# 前端請用 code 判斷，不要比對中文訊息
# ============================================================

def to_http_error(error: auth.AuthError):

    return HTTPException(
        status_code=error.status_code,
        detail={
            "code": error.code,
            "message": error.message
        }
    )


# ============================================================
# 3. Request Model
# ============================================================

class RegisterRequest(BaseModel):

    student_id: str = Field(
        ...,
        description="學號，必須是資料庫裡存在的學生，例如 C110001"
    )

    password: str = Field(
        ...,
        description="密碼，至少 6 個字元"
    )

    username: str | None = Field(
        default=None,
        description="登入帳號，不填就用學號"
    )

    display_name: str | None = Field(
        default=None,
        description="顯示名稱，不填就自動用學生姓名"
    )


class LoginRequest(BaseModel):

    username: str = Field(
        ...,
        description="登入帳號，預設是學號，例如 C110001"
    )

    password: str = Field(
        ...,
        description="密碼"
    )


class ChangePasswordRequest(BaseModel):

    username: str = Field(..., description="登入帳號")

    old_password: str = Field(..., description="舊密碼")

    new_password: str = Field(..., description="新密碼，至少 6 個字元")


class VerifyRequest(BaseModel):

    token: str = Field(
        ...,
        description="要驗證的使用者 token"
    )


# ============================================================
# 4. 註冊
#
# 只能用「資料庫裡存在的學號」註冊，
# 而且一個學號只能註冊一次
# ============================================================

@router.post("/register")
def register_api(request: RegisterRequest) -> dict[str, Any]:

    if not auth.is_register_open():

        raise HTTPException(
            status_code=403,
            detail={
                "code": "register_closed",
                "message": "目前不開放註冊"
            }
        )

    try:

        account = auth.register(
            student_id=request.student_id,
            password=request.password,
            username=request.username,
            display_name=request.display_name
        )

    except auth.AuthError as error:

        raise to_http_error(error)

    return {
        "success": True,
        "data": account
    }


# ============================================================
# 5. 登入
#
# 回傳：
#
# {
#     "success": true,
#     "data": {
#         "token": "...",
#         "token_type": "Bearer",
#         "expires_at": "2026-08-21T02:00:00+00:00",
#         "expires_in": 43200,
#         "account": {
#             "username": "C110001",
#             "student_id": "C110001",
#             "display_name": "林哲宇",
#             "role": "student",
#             "last_login_at": "..."
#         }
#     }
# }
#
# 前端要記下來的是 token 和 account.student_id
# ============================================================

@router.post("/login")
def login_api(request: LoginRequest) -> dict[str, Any]:

    try:

        result = auth.login(
            username=request.username,
            password=request.password
        )

    except auth.AuthError as error:

        raise to_http_error(error)

    return {
        "success": True,
        "data": result
    }


# ============================================================
# 6. 我是誰
#
# 前端重新整理頁面之後打這支，
# 200 就是還登入著，401 就跳回登入頁
# ============================================================

@router.get("/me")
def me_api(account: dict = Depends(get_current_account)) -> dict[str, Any]:

    return {
        "success": True,
        "data": account
    }


# ============================================================
# 7. 登出
#
# 不論 token 是真是假都回成功，
# 前端只要清掉自己存的 token 就好
# ============================================================

@router.post("/logout")
def logout_api(token: str = Depends(get_token)) -> dict[str, Any]:

    auth.logout(token)

    return {
        "success": True,
        "data": {
            "message": "已登出"
        }
    }


# ============================================================
# 8. 修改密碼
#
# 改成功之後所有裝置的 token 都會失效，要重新登入
# ============================================================

@router.post("/password")
def change_password_api(request: ChangePasswordRequest) -> dict[str, Any]:

    try:

        auth.change_password(
            username=request.username,
            old_password=request.old_password,
            new_password=request.new_password
        )

    except auth.AuthError as error:

        raise to_http_error(error)

    return {
        "success": True,
        "data": {
            "message": "密碼已更新，請重新登入"
        }
    }


# ============================================================
# 9. 驗證 Token（後端對後端）
#
# 這支要帶 SQL_AGENT_API_KEY
#
# 用途：
#
# Main Router 收到前端的 token，
# 打這支換回真正的 student_id，
# 再拿這個 student_id 去查資料
#
#
# 為什麼不讓前端直接傳 student_id 就好？
#
# 因為前端傳什麼我們都擋不住
#
#     {"student_id": "C110002"}
#
# 隨便改一個學號就看得到別人的成績
#
# token 是我們自己發的、存在資料庫、會過期、可以撤銷，
# 所以「student_id 要由 token 換出來」，不能由前端說了算
# ============================================================

@router.post(
    "/verify",
    dependencies=[Depends(api_auth.require_api_key)]
)
def verify_api(request: VerifyRequest) -> dict[str, Any]:

    account = auth.verify_token(request.token)

    if account is None:

        return {
            "success": True,
            "data": {
                "valid": False,
                "student_id": None,
                "account": None
            }
        }

    return {
        "success": True,
        "data": {
            "valid": True,
            "student_id": account["student_id"],
            "account": account
        }
    }
