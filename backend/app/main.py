import asyncio
import secrets
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from fastapi.middleware.cors import CORSMiddleware

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / '.env', override=False)

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import commerce
from .database import Base, SessionLocal, engine, get_db
from .demo import demo_user_id
from .models import Profile, User
from .order_simulator import advance_orders
from .schemas import AddInput, CartOutput, MenuOutput, OrderOutput, PlaceInput, PreviewOutput, RestaurantOutput
from mcp_server.server import create_mcp_app


async def simulator():
    while True:
        with SessionLocal.begin() as db:
            advance_orders(db)
        await asyncio.sleep(2)


def transaction():
    with SessionLocal() as db:
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    task = asyncio.create_task(simulator())
    try:
        async with mcp_app.router.lifespan_context(mcp_app):
            yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def get_current_user_id(
    authorization: str | None = Header(default=None),
    db: Session = Depends(transaction),
) -> int:
    if not authorization:
        return demo_user_id(db)
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid Authorization header")
    token = authorization.split(" ", 1)[1].strip()
    user = db.query(User).filter(User.api_token == token).first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid Bearer token")
    return user.id


class EvalTokenRequest(BaseModel):
    diet: str = "nonveg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    budget: int = 500


mcp_app = create_mcp_app()
app = FastAPI(title="Twiggy Commerce", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/api/eval/token")
def create_eval_token(payload: EvalTokenRequest, db: Session = Depends(transaction)):
    token = secrets.token_urlsafe(32)
    user = User(api_token=token)
    db.add(user)
    db.flush()
    profile = Profile(
        user_id=user.id,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget_paise=payload.budget * 100,
    )
    db.add(profile)
    return {"token": token}


@app.get("/api/restaurants", response_model=list[RestaurantOutput])
def restaurants(
    city: str,
    cuisine: str | None = None,
    veg: bool = False,
    max_price_paise: int | None = Query(None, ge=0),
    min_rating: float = Query(0, ge=0, le=5),
    max_eta: int | None = Query(None, ge=0),
    open_only: bool = True,
    db: Session = Depends(get_db),
):
    return commerce.search_restaurants(db, city, cuisine, veg, max_price_paise, min_rating, max_eta, open_only)


@app.get("/api/restaurants/{restaurant_id}/menu", response_model=MenuOutput)
def menu(restaurant_id: str, db: Session = Depends(get_db)):
    return commerce.get_menu(db, restaurant_id)


@app.get("/api/cart", response_model=CartOutput)
def cart(user_id: int = Depends(get_current_user_id), db: Session = Depends(transaction)):
    return commerce.view_cart(db, user_id)


@app.delete("/api/cart", response_model=CartOutput)
def clear_cart(user_id: int = Depends(get_current_user_id), db: Session = Depends(transaction)):
    return commerce.clear_cart(db, user_id)


@app.post("/api/cart/items", response_model=CartOutput)
def add_item(body: AddInput, user_id: int = Depends(get_current_user_id), db: Session = Depends(transaction)):
    return commerce.add_to_cart(db, user_id, body.dish_id, body.quantity)


@app.post("/api/orders/preview", response_model=PreviewOutput)
def preview(user_id: int = Depends(get_current_user_id), db: Session = Depends(transaction)):
    return commerce.preview_order(db, user_id)


@app.post("/api/orders", response_model=OrderOutput)
def place(body: PlaceInput, user_id: int = Depends(get_current_user_id), db: Session = Depends(transaction)):
    return commerce.place_order(db, user_id, body.confirmation_id, body.secondary_confirmed)


@app.get("/api/orders/{order_id}", response_model=OrderOutput)
def track(order_id: int, user_id: int = Depends(get_current_user_id), db: Session = Depends(get_db)):
    return commerce.track_order(db, user_id, order_id)


@app.post("/api/orders/{order_id}/cancel", response_model=OrderOutput)
def cancel(order_id: int, user_id: int = Depends(get_current_user_id), db: Session = Depends(transaction)):
    return commerce.cancel_order(db, user_id, order_id)


from .chat import router as chat_router

app.include_router(chat_router)
app.mount("/", mcp_app)