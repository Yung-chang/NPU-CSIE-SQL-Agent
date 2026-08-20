import os

from typing import Any

from fastapi import Depends
from fastapi import FastAPI
from fastapi import HTTPException

from fastapi.middleware.cors import CORSMiddleware

from pydantic import BaseModel, Field

from src import api_auth
from src import auth
from src.access import resolve_access
from src.auth_api import router as auth_router
from src.env_loader import load_env
from src.sql_agent import query as run_sql_agent


load_env()


# ============================================================
# 1. FastAPI
#
# 兩種驗證，不要搞混：
#
#     帳號密碼（使用者 / App 直接連）
#         先打 /auth/login 拿 token，之後每支都帶
#
#             Authorization: Bearer <token>
#
#         打 /sql/query 時，student_id 會由 token 換出來，
#         App 不用（也不能）自己指定
#
#     API Key（服務對服務，例如 Main Router）
#         .env 設定 SQL_AGENT_API_KEY 之後，
#         /intents、/auth/verify 必須帶，/sql/query 可以帶
#
#             X-API-Key: <key>
#
# / 與 /health 永遠公開，
# 這樣 Main Router 不用拿到 Key 也能做健康檢查
#
# /auth/register、/auth/login 也公開，
# 因為那是給瀏覽器直接打的（理由寫在 src/auth_api.py 開頭）
#
# 沒設定 SQL_AGENT_API_KEY → API Key 驗證整個關閉（本機開發用）
# ============================================================

app = FastAPI(
    title="NPU CSIE SQL Agent API",
    description=(
        "澎科大資訊工程系 RAG Multi-Agent　SQL Agent API\n\n"
        "**App 直接連**：先打 `/auth/login` 拿 token，"
        "再把 token 填進右上角 Authorize 的 **HTTPBearer**，"
        "之後 `/sql/query` 會自動查這個人的資料。\n\n"
        "**服務對服務**：有設 API Key 時，填進 Authorize 的 "
        "**APIKeyHeader**（`X-API-Key`）。"
    ),
    version="1.2.0"
)


# ============================================================
# 1-1. CORS
#
# 前端是網頁，網頁去打「不同網址」的 API 會被瀏覽器擋下來，
# 除非伺服器主動說「我允許這個來源」，這就是 CORS
#
# 症狀是前端 Console 出現：
#
#     blocked by CORS policy
#
# 但後端 log 看起來一切正常（因為請求根本沒送進來）
#
#
# 預設 * 是為了讓組員在自己電腦上開哪個 port 都能連
#
# 要收緊的話在 .env 設（逗號分隔）：
#
#     CORS_ALLOW_ORIGINS=http://localhost:5173,http://192.168.1.50:3000
# ============================================================

def get_cors_origins():

    raw = os.getenv("CORS_ALLOW_ORIGINS", "*").strip()

    if raw == "*" or not raw:

        return ["*"]

    return [
        item.strip()
        for item in raw.split(",")
        if item.strip()
    ]


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"]
)


# ============================================================
# 1-2. 掛上 /auth/*
#
# 註冊、登入、我是誰、登出、改密碼、驗證 token
#
# 實作在 src/auth_api.py 和 src/auth.py
# ============================================================

app.include_router(auth_router)


# ============================================================
# 2. Request Model
# ============================================================

class SQLQueryRequest(BaseModel):

    query: str = Field(
        ...,
        description="使用者問題，例如：我修了多少學分？"
    )

    student_id: str | None = Field(
        default=None,
        description=(
            "學號，例如 C110001。"
            "有帶 Authorization: Bearer <登入 token> 時「不用填」，"
            "系統會用 token 換，填了也會被蓋掉。"
        )
    )

    use_llm: bool = Field(
        default=True,
        description="規則模板沒命中時，是否允許 LLM 生成 SQL"
    )

    max_rows: int = Field(
        default=100,
        ge=1,
        le=200,
        description="最多回傳幾筆資料"
    )


# ============================================================
# 3. Data Model
# ============================================================

class SQLQueryData(BaseModel):

    query: str

    intent: str

    mode: str

    student_id: str | None

    extracted_params: dict[str, Any]

    sql: str | None

    sql_params: list[Any]

    columns: list[str]

    row_count: int

    results: list[dict[str, Any]]

    summary: str

    warning: str | None


# ============================================================
# 4. Response Model
#
# 與 Retrieval Agent 一致：
#
# {
#     "success": true,
#     "data": {...}
# }
# ============================================================

class SQLQueryResponse(BaseModel):

    success: bool

    data: SQLQueryData


# ============================================================
# 5. 首頁
# ============================================================

@app.get("/")
def home():

    return {
        "service": "NPU CSIE SQL Agent",
        "version": "1.2.0",
        "status": "running",
        "auth_required": api_auth.is_enabled(),
        "login_enabled": True,
        "register_open": auth.is_register_open()
    }


# ============================================================
# 6. Health Check
#
# 這支不需要 API Key
#
# 順便回傳 auth_required，
# 組員的 APP 啟動時打這支就知道要不要準備 Key
#
# register_open：前端可以用這個決定要不要顯示「註冊」按鈕
# ============================================================

@app.get("/health")
def health():

    return {
        "status": "ok",
        "service": "sql-agent",
        "auth_required": api_auth.is_enabled(),
        "login_enabled": True,
        "register_open": auth.is_register_open()
    }


# ============================================================
# 7. 支援的 Intent 清單
#
# 方便 Main Router 知道這個 Agent 能做什麼
# ============================================================

@app.get(
    "/intents",
    dependencies=[Depends(api_auth.require_api_key)]
)
def intents():

    from src.sql_templates import TEMPLATE_BUILDERS

    return {
        "service": "sql-agent",
        "intents": sorted(TEMPLATE_BUILDERS.keys())
    }


# ============================================================
# 8. SQL Query API
#
# 兩種呼叫方式都可以（見 src/access.py）：
#
#     App 直接連
#         Authorization: Bearer <登入 token>
#         → student_id 由 token 換出來，body 不用填
#
#     Main Router 之類的後端服務
#         X-API-Key: <key>
#         → student_id 用 body 傳進來的
# ============================================================

@app.post(
    "/sql/query",
    response_model=SQLQueryResponse
)
def sql_query_api(
    request: SQLQueryRequest,
    access: dict = Depends(resolve_access)
):

    # --------------------------------------------------------
    # 清理 Query
    # --------------------------------------------------------

    user_query = request.query.strip()

    # --------------------------------------------------------
    # 空 Query
    # --------------------------------------------------------

    if not user_query:

        raise HTTPException(
            status_code=400,
            detail="query 不可以是空白"
        )

    # --------------------------------------------------------
    # 決定要查誰的資料
    #
    # 有登入 token  →  一律用 token 換出來的學號
    # 沒有          →  用 body 傳進來的
    #
    # 這一行就是「不能查別人成績」的關鍵
    # --------------------------------------------------------

    student_id = access["student_id"] or request.student_id

    # --------------------------------------------------------
    # 執行
    # --------------------------------------------------------

    try:

        result = run_sql_agent(
            query=user_query,
            student_id=student_id,
            use_llm=request.use_llm,
            max_rows=request.max_rows
        )

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=f"SQL Agent 發生錯誤：{str(error)}"
        )

    # --------------------------------------------------------
    # 固定 Response
    # --------------------------------------------------------

    return {
        "success": True,
        "data": result
    }
