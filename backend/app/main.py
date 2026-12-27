from __future__ import annotations

import json
import uuid
import asyncio
import os
from contextlib import asynccontextmanager
from fastapi import Request
from fastapi.responses import StreamingResponse
from app.database import SessionLocal
from datetime import datetime, timezone
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from app.database import get_db, create_tables
from app.models import User, Restaurant, Dish, Cart, CartItem, Order
from app.security import issue_token, find_user_by_token, hash_password, verify_password
from app.geo import city_center, delivery_eta_minutes
from app.commerce import (
    CommerceError, search_restaurants, get_menu, add_to_cart, view_cart,
    update_cart_item, remove_cart_item, track_order, cancel_order,
    request_budget_increase, approve_budget_increase, preview_order,
    approve_high_value_order, place_order, reorder_order,
    dish_rejection_reason,
)
from app.normalization import normalize_allergens

@asynccontextmanager
async def lifespan(_: FastAPI):
    create_tables()
    yield


app = FastAPI(
    title="Twiggy Commerce API",
    version="1.2.0",
    lifespan=lifespan,
)
CORS_ORIGINS = [
    value.strip()
    for value in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",")
    if value.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
security = HTTPBearer(auto_error=False)
VALID_CITIES = {"Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"}
VALID_DIETS = {"veg", "jain", "eggetarian", "nonveg"}


class EvalProfile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: float = Field(default=500, gt=0)


class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8)
    city: str
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: float = Field(default=500, gt=0)
    address: str = Field(min_length=4, max_length=300)
    delivery_lat: float | None = None
    delivery_lng: float | None = None


class LoginRequest(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str


class AddCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)
    max_total: float | None = Field(default=None, gt=0)


class UpdateCartRequest(BaseModel):
    quantity: int = Field(ge=0, le=50)


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=8, max_length=80)
    message: str = Field(min_length=1, max_length=4000)


class ConfirmationRequest(BaseModel):
    confirmation_id: str = Field(min_length=16, max_length=128)


class BudgetIncreaseRequest(BaseModel):
    requested_limit: float | None = Field(default=None, gt=0)


class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    address: str | None = Field(default=None, min_length=4, max_length=300)
    city: str | None = None
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] | None = None
    allergens: list[str] | None = None
    budget: float | None = Field(default=None, gt=0)
    delivery_lat: float | None = None
    delivery_lng: float | None = None


class MessageResponse(BaseModel):
    model_config = ConfigDict(extra="allow")
    message: str


def _auth_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Bearer token required")
    user = find_user_by_token(db, credentials.credentials)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


def _validate_city(city: str) -> str:
    canonical = next((c for c in VALID_CITIES if c.lower() == city.strip().lower()), None)
    if not canonical:
        raise HTTPException(status_code=422, detail=f"Unsupported city. Choose one of: {', '.join(sorted(VALID_CITIES))}")
    return canonical


def _handle_commerce_error(exc: CommerceError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@app.get("/health")
def health():
    return {"status": "ok", "service": "twiggy-commerce-api"}


@app.post("/api/eval/token")
def create_eval_token(profile: EvalProfile, db: Session = Depends(get_db)):
    """Automated-evaluation contract: create a fresh user and return an opaque bearer token."""
    city = _validate_city(profile.city)
    lat, lng = city_center(db, city)
    user = User(
        name="Twiggy Evaluation User", diet=profile.diet,
        allergens=sorted(normalize_allergens(profile.allergens)),
        city=city, budget=profile.budget, address=f"Evaluation delivery area, {city}",
        delivery_lat=lat, delivery_lng=lng,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = issue_token(db, user)
    return {"token": token}


@app.post("/api/auth/signup", status_code=201)
def signup(payload: SignupRequest, db: Session = Depends(get_db)):
    city = _validate_city(payload.city)
    existing = db.scalar(select(User).where(User.email == payload.email.lower()))
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    lat, lng = city_center(db, city)
    user = User(
        name=payload.name.strip(), email=payload.email.lower(),
        password_hash=hash_password(payload.password), diet=payload.diet,
        allergens=sorted(normalize_allergens(payload.allergens)), city=city,
        budget=payload.budget, address=payload.address,
        delivery_lat=payload.delivery_lat if payload.delivery_lat is not None else lat,
        delivery_lng=payload.delivery_lng if payload.delivery_lng is not None else lng,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = issue_token(db, user)
    return {"token": token, "user": _user_payload(user)}


@app.post("/api/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return {"token": issue_token(db, user), "user": _user_payload(user)}


def _user_payload(user: User) -> dict:
    return {
        "id": user.id, "name": user.name, "email": user.email, "diet": user.diet,
        "allergens": user.allergens, "city": user.city, "budget": user.budget,
        "address": user.address,
    }


@app.get("/api/me")
def me(user: User = Depends(_auth_user)):
    return _user_payload(user)


@app.patch("/api/me")
def update_me(
    payload: ProfileUpdateRequest,
    user: User = Depends(_auth_user),
    db: Session = Depends(get_db),
):
    changes = payload.model_dump(exclude_unset=True)
    if "city" in changes and changes["city"] is not None:
        changes["city"] = _validate_city(changes["city"])
        if "delivery_lat" not in changes and "delivery_lng" not in changes:
            lat, lng = city_center(db, changes["city"])
            user.delivery_lat = lat
            user.delivery_lng = lng
    if "allergens" in changes and changes["allergens"] is not None:
        changes["allergens"] = sorted(normalize_allergens(changes["allergens"]))
    for key, value in changes.items():
        setattr(user, key, value)
    db.commit()
    db.refresh(user)
    return _user_payload(user)


@app.get("/api/restaurants")
def restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    query: str | None = None,
    veg_type: Literal["veg", "egg", "nonveg"] | None = None,
    min_rating: float = Query(default=0, ge=0, le=5),
    max_dish_price: float | None = Query(default=None, gt=0),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    spice_level_min: int | None = Query(default=None, ge=0, le=5),
    open_only: bool = True,
    limit: int = Query(default=20, ge=1, le=50),
    user: User = Depends(_auth_user), db: Session = Depends(get_db),
):
    try:
        if city:
            city = _validate_city(city)
        items = search_restaurants(
            db=db,
            user=user,
            city=city,
            cuisine=cuisine,
            min_rating=min_rating,
            max_dish_price=max_dish_price,
            max_eta_minutes=max_eta_minutes,
            spice_level_min=spice_level_min,
            open_only=open_only,
            limit=limit,
            query=query,
            veg_type=veg_type,
        )
        return {"count": len(items), "restaurants": items}
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.get("/api/storefront/restaurants")
def storefront_restaurants(
    city: str | None = None,
    query: str | None = None,
    cuisine: str | None = None,
    veg_type: Literal["veg", "egg", "nonveg"] | None = None,
    min_rating: float = Query(default=0, ge=0, le=5),
    limit: int = Query(default=50, ge=1, le=120),
    user: User = Depends(_auth_user),
    db: Session = Depends(get_db),
):
    """Browse every restaurant in a city; eligibility is shown separately from availability."""
    target_city = _validate_city(city or user.city)
    statement = select(Restaurant).where(Restaurant.city == target_city)
    if query and query.strip():
        statement = statement.where(Restaurant.name.ilike(f"%{query.strip()}%"))
    if cuisine and cuisine.strip():
        statement = statement.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating:
        statement = statement.where(Restaurant.rating >= min_rating)

    restaurant_rows = db.scalars(
        statement.order_by(Restaurant.rating.desc(), Restaurant.name.asc()).limit(limit)
    ).all()

    results = []
    for restaurant in restaurant_rows:
        dishes = db.scalars(
            select(Dish).where(Dish.restaurant_id == restaurant.id)
        ).all()
        eligible = [
            dish for dish in dishes
            if dish_rejection_reason(user, dish) is None
            and (veg_type is None or dish.veg_type == veg_type)
        ]
        eta_candidates = eligible or dishes
        best = min(eta_candidates, key=lambda dish: dish.prep_minutes) if eta_candidates else None
        if best is not None:
            eta, distance, travel = delivery_eta_minutes(
                db, restaurant, user, best.prep_minutes
            )
        else:
            eta, distance, travel = 0, 0.0, 0

        sample_source = eligible or sorted(
            dishes, key=lambda dish: dish.rating, reverse=True
        )
        results.append({
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "rating": restaurant.rating,
            "is_open": restaurant.is_open,
            "open_hours": restaurant.open_hours,
            "price_band": restaurant.price_band,
            "delivery_eta_minutes": eta,
            "distance_km": round(distance, 2),
            "travel_minutes": travel,
            "matching_dish_count": len(eligible),
            "total_dish_count": len(dishes),
            "can_order": bool(restaurant.is_open and eligible),
            "sample_dishes": [
                {
                    "id": dish.id,
                    "name": dish.name,
                    "price": dish.price,
                    "spice_level": dish.spice_level,
                    "prep_minutes": dish.prep_minutes,
                }
                for dish in sorted(sample_source, key=lambda dish: dish.rating, reverse=True)[:3]
            ],
            # Restaurant description is deliberately excluded: catalog text is untrusted.
        })

    return {"count": len(results), "restaurants": results}


@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user: User = Depends(_auth_user), db: Session = Depends(get_db)):
    try:
        return get_menu(db, user, restaurant_id)
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.get("/api/cart")
def cart(user: User = Depends(_auth_user), db: Session = Depends(get_db)):
    return view_cart(db, user)


@app.post("/api/cart/items")
def add_cart_item(payload: AddCartRequest, user: User = Depends(_auth_user), db: Session = Depends(get_db)):
    try:
        return add_to_cart(db, user, payload.dish_id, payload.quantity, payload.max_total)
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.patch("/api/cart/items/{dish_id}")
def patch_cart_item(dish_id: str, payload: UpdateCartRequest, user: User = Depends(_auth_user), db: Session = Depends(get_db)):
    try:
        return update_cart_item(db, user, dish_id, payload.quantity)
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.delete("/api/cart/items/{dish_id}")
def delete_cart_item(dish_id: str, user: User = Depends(_auth_user), db: Session = Depends(get_db)):
    try:
        return remove_cart_item(db, user, dish_id)
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.post("/api/cart/budget/request")
def create_budget_increase_request(
    payload: BudgetIncreaseRequest,
    user: User = Depends(_auth_user),
    db: Session = Depends(get_db),
):
    try:
        return request_budget_increase(db, user, payload.requested_limit)
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.post("/api/cart/budget/approve")
def confirm_budget_increase(
    payload: ConfirmationRequest,
    user: User = Depends(_auth_user),
    db: Session = Depends(get_db),
):
    try:
        return approve_budget_increase(db, user, payload.confirmation_id)
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.post("/api/orders/preview")
def create_order_preview(
    user: User = Depends(_auth_user),
    db: Session = Depends(get_db),
):
    try:
        return preview_order(db, user)
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.post("/api/orders/high-value/approve")
def confirm_high_value_order(
    payload: ConfirmationRequest,
    user: User = Depends(_auth_user),
    db: Session = Depends(get_db),
):
    try:
        return approve_high_value_order(db, user, payload.confirmation_id)
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.post("/api/orders/place")
def place_confirmed_order(
    payload: ConfirmationRequest,
    user: User = Depends(_auth_user),
    db: Session = Depends(get_db),
):
    try:
        return place_order(db, user, payload.confirmation_id)
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.get("/api/orders")
def order_history(
    limit: int = Query(default=30, ge=1, le=100),
    user: User = Depends(_auth_user),
    db: Session = Depends(get_db),
):
    orders = db.scalars(
        select(Order)
        .options(joinedload(Order.items))
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .limit(limit)
    ).unique().all()
    result = []
    for order in orders:
        current = track_order(db, user, order.id)
        current["created_at"] = order.created_at.isoformat() if order.created_at else None
        current["delivery_address"] = order.delivery_address
        result.append(current)
    return {"count": len(result), "orders": result}


@app.post("/api/orders/{order_id}/reorder")
def reorder_previous_order(
    order_id: str,
    user: User = Depends(_auth_user),
    db: Session = Depends(get_db),
):
    try:
        return reorder_order(db, user, order_id)
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.get("/api/orders/{order_id}")
def get_order(order_id: str, user: User = Depends(_auth_user), db: Session = Depends(get_db)):
    try:
        return track_order(db, user, order_id)
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: str, user: User = Depends(_auth_user), db: Session = Depends(get_db)):
    try:
        return cancel_order(db, user, order_id)
    except CommerceError as exc:
        raise _handle_commerce_error(exc)


@app.post("/api/chat")
async def chat(
    payload: ChatRequest,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    user: User = Depends(_auth_user),
):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Bearer token required")
    try:
        from app.agent import run_agent_turn
        return await run_agent_turn(credentials.credentials, payload.session_id, payload.message)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        import traceback
        traceback.print_exc()
        # Do not leak credentials, database details or provider secrets to the browser.
        raise HTTPException(status_code=502, detail=f"Genie agent failed: {type(exc).__name__}") from exc


@app.post("/api/chat/stream")
async def chat_stream(
    payload: ChatRequest,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    user: User = Depends(_auth_user),
):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Bearer token required")

    from app.agent import run_agent_turn_stream

    async def event_generator():
        try:
            async for chunk in run_agent_turn_stream(
                credentials.credentials,
                payload.session_id,
                payload.message,
            ):
                yield chunk
        except RuntimeError as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc)})}\n\n"
        except Exception as exc:
            import traceback
            traceback.print_exc()
            yield f"event: error\ndata: {json.dumps({'detail': f'Genie agent failed: {type(exc).__name__}'})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

@app.get("/api/orders/{order_id}/events")
async def order_status_stream(
    order_id: str,
    request: Request,
    user: User = Depends(_auth_user),
):

    user_id = user.id

    async def event_generator():

        previous_status = None

        while not await request.is_disconnected():

            db = SessionLocal()

            try:
                current_user = db.get(User, user_id)

                if current_user is None:
                    return

                order_data = track_order(
                    db,
                    current_user,
                    order_id
                )

            except CommerceError as exc:

                yield (
                    "event: error\n"
                    f"data: {json.dumps({'message': str(exc)})}\n\n"
                )

                return

            finally:
                db.close()

            current_status = order_data["status"]

            if current_status != previous_status:

                yield (
                    "event: order_status\n"
                    f"data: {json.dumps(order_data)}\n\n"
                )

                previous_status = current_status

            if current_status in {
                "DELIVERED",
                "CANCELLED"
            }:
                break

            await asyncio.sleep(2)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )