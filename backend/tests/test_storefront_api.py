from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Restaurant, Dish, User
from app.security import issue_token

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


@pytest.fixture()
def api_context():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, expire_on_commit=False)

    db = TestingSession()
    restaurants = json.loads((DATA / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))

    for row in restaurants:
        db.add(Restaurant(**row))
    for row in dishes:
        db.add(Dish(**row))
    db.commit()

    user = User(
        name="Storefront Test",
        email="storefront-test@example.com",
        diet="veg",
        allergens=[],
        city="Bengaluru",
        budget=250,
        address="Indiranagar, Bengaluru",
        delivery_lat=12.9716,
        delivery_lng=77.5946,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = issue_token(db, user)

    def override_get_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    try:
        yield client, token, TestingSession
    finally:
        app.dependency_overrides.clear()
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def auth(token: str):
    return {"Authorization": f"Bearer {token}"}


def test_profile_update_and_restaurant_catalogue(api_context):
    client, token, _ = api_context

    profile = client.get("/api/me", headers=auth(token))
    assert profile.status_code == 200
    assert profile.json()["city"] == "Bengaluru"

    updated = client.patch(
        "/api/me",
        headers=auth(token),
        json={"name": "Updated Name", "budget": 600, "allergens": ["peanuts"]},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Updated Name"
    assert updated.json()["budget"] == 600
    assert updated.json()["allergens"] == ["peanut"]

    catalogue = client.get(
        "/api/storefront/restaurants?city=Bengaluru&limit=50",
        headers=auth(token),
    )
    assert catalogue.status_code == 200
    assert catalogue.json()["count"] == 20
    assert all("description" not in row for row in catalogue.json()["restaurants"])


def test_storefront_budget_checkout_and_order_history(api_context):
    client, token, session_factory = api_context

    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == "storefront-test@example.com"))
        dish = db.scalars(
            select(Dish)
            .join(Restaurant)
            .where(
                Dish.veg_type == "veg",
                Dish.price > 125,
                Restaurant.city == "Bengaluru",
                Restaurant.is_open.is_(True),
            )
            .order_by(Dish.price.desc())
        ).first()
        assert user is not None and dish is not None
        dish_id = dish.id

    added = client.post(
        "/api/cart/items",
        headers=auth(token),
        json={"dish_id": dish_id, "quantity": 2},
    )
    assert added.status_code == 200
    assert added.json()["budget_exceeded"] is True

    blocked_preview = client.post("/api/orders/preview", headers=auth(token))
    assert blocked_preview.status_code == 400

    request = client.post(
        "/api/cart/budget/request",
        headers=auth(token),
        json={"requested_limit": added.json()["total"]},
    )
    assert request.status_code == 200

    approved = client.post(
        "/api/cart/budget/approve",
        headers=auth(token),
        json={"confirmation_id": request.json()["budget_confirmation_id"]},
    )
    assert approved.status_code == 200
    assert approved.json()["budget_exceeded"] is False

    preview = client.post("/api/orders/preview", headers=auth(token))
    assert preview.status_code == 200
    assert preview.json()["confirmation_id"]

    placed = client.post(
        "/api/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview.json()["confirmation_id"]},
    )
    assert placed.status_code == 200
    assert placed.json()["status"] == "PLACED"

    history = client.get("/api/orders", headers=auth(token))
    assert history.status_code == 200
    assert history.json()["count"] == 1
    assert history.json()["orders"][0]["order_id"] == placed.json()["order_id"]

    reordered = client.post(
        f"/api/orders/{placed.json()['order_id']}/reorder",
        headers=auth(token),
    )
    assert reordered.status_code == 200
    assert len(reordered.json()["items"]) == 1


def test_signup_and_login_contract(api_context):
    client, _, _ = api_context
    signup = client.post(
        "/api/auth/signup",
        json={
            "name": "New Storefront User",
            "email": "new-storefront@example.com",
            "password": "TwiggyPass123!",
            "address": "Koramangala, Bengaluru",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanuts"],
            "budget": 750,
        },
    )
    assert signup.status_code == 201
    assert signup.json()["token"]
    assert signup.json()["user"]["email"] == "new-storefront@example.com"

    login = client.post(
        "/api/auth/login",
        json={"email": "new-storefront@example.com", "password": "TwiggyPass123!"},
    )
    assert login.status_code == 200
    assert login.json()["token"]

    me = client.get("/api/me", headers=auth(login.json()["token"]))
    assert me.status_code == 200
    assert me.json()["name"] == "New Storefront User"


def test_high_value_checkout_requires_server_side_second_confirmation(api_context):
    client, token, session_factory = api_context
    with session_factory() as db:
        dish = db.scalars(
            select(Dish)
            .join(Restaurant)
            .where(
                Dish.veg_type == "veg",
                Dish.price > 100,
                Restaurant.city == "Bengaluru",
                Restaurant.is_open.is_(True),
            )
            .order_by(Dish.price.desc())
        ).first()
        assert dish is not None
        dish_id = dish.id

    added = client.post(
        "/api/cart/items",
        headers=auth(token),
        json={"dish_id": dish_id, "quantity": 25},
    )
    assert added.status_code == 200
    total = added.json()["total"]
    assert total > 2000

    budget_request = client.post(
        "/api/cart/budget/request",
        headers=auth(token),
        json={"requested_limit": total},
    )
    assert budget_request.status_code == 200
    approved_budget = client.post(
        "/api/cart/budget/approve",
        headers=auth(token),
        json={"confirmation_id": budget_request.json()["budget_confirmation_id"]},
    )
    assert approved_budget.status_code == 200

    preview = client.post("/api/orders/preview", headers=auth(token))
    assert preview.status_code == 200
    confirmation_id = preview.json()["confirmation_id"]

    premature = client.post(
        "/api/orders/place",
        headers=auth(token),
        json={"confirmation_id": confirmation_id},
    )
    assert premature.status_code == 400

    approval = client.post(
        "/api/orders/high-value/approve",
        headers=auth(token),
        json={"confirmation_id": confirmation_id},
    )
    assert approval.status_code == 200
    assert approval.json()["approved"] is True

    placed = client.post(
        "/api/orders/place",
        headers=auth(token),
        json={"confirmation_id": confirmation_id},
    )
    assert placed.status_code == 200
    assert placed.json()["status"] == "PLACED"
