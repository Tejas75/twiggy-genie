import asyncio
import json
import secrets
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import CITY_DEFAULT_COORDS
from app.db import SessionLocal, User, init_db
from app.mcp_server import current_user_token, mcp
from app.agent import run_genie_turn
from app import service


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy + Genie API & MCP", lifespan=lifespan)

mcp_asgi = mcp.streamable_http_app()


@app.middleware("http")
async def mcp_auth_middleware(request: Request, call_next):
    if request.url.path.startswith("/mcp"):
        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            return JSONResponse({"error": "Missing Bearer token"}, status_code=401)
        token = auth[7:].strip()
        tok_reset = current_user_token.set(token)
        try:
            return await call_next(request)
        finally:
            current_user_token.reset(tok_reset)
    return await call_next(request)


app.mount("/mcp", mcp_asgi)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> User:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    token = authorization[7:].strip()
    user = db.query(User).filter(User.token == token).first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")
    return user


class EvalTokenRequest(BaseModel):
    diet: str = Field(..., pattern="^(veg|jain|eggetarian|nonveg)$")
    allergens: list[str] = Field(default_factory=list)
    city: str = "Pune"
    budget: int = 500


@app.post("/api/eval/token")
def create_eval_token(body: EvalTokenRequest, db: Session = Depends(get_db)):
    token = f"twg_{secrets.token_hex(24)}"
    lat, lng = CITY_DEFAULT_COORDS.get(body.city.lower(), (18.5204, 73.8567))
    user = User(
        id=f"U-{uuid.uuid4().hex[:8]}",
        token=token,
        diet=body.diet,
        allergens=body.allergens,
        city=body.city,
        budget=body.budget,
        lat=lat,
        lng=lng,
    )
    db.add(user)
    db.commit()
    return {"token": token}


class ChatRequest(BaseModel):
    message: str
    history: list[dict] = Field(default_factory=list)


@app.post("/api/chat")
async def chat_with_genie(body: ChatRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    result = await asyncio.to_thread(run_genie_turn, user, body.history, body.message)
    for tc in result["tool_calls"]:
        if tc["tool"] == "place_order" and isinstance(tc.get("result"), dict) and "order_id" in tc["result"]:
            asyncio.create_task(service.simulate_order_lifecycle(tc["result"]["order_id"]))
    cart = service.view_cart(db, user)
    return {**result, "cart": cart}


@app.get("/api/cart")
def api_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.view_cart(db, user)


@app.get("/api/orders/{order_id}/stream")
async def stream_order(order_id: str, token: str):
    async def event_gen():
        for _ in range(30):
            db = SessionLocal()
            try:
                user = db.query(User).filter(User.token == token).first()
                if not user:
                    yield f"data: {json.dumps({'error': 'unauthorized'})}\n\n"
                    return
                status_data = service.track_order(db, user, order_id)
                yield f"data: {json.dumps(status_data)}\n\n"
                if status_data["status"] in ("DELIVERED", "CANCELLED"):
                    return
            finally:
                db.close()
            await asyncio.sleep(3)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def serve_ui():
    return FileResponse(Path(__file__).parent / "static" / "index.html")
