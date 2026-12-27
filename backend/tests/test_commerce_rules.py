from __future__ import annotations
import json
from pathlib import Path
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import User, Restaurant, Dish
from app.commerce import (
    CommerceError, add_to_cart, preview_order, place_order,
    search_restaurants,
)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    LocalSession = sessionmaker(bind=engine, expire_on_commit=False)
    session = LocalSession()
    restaurants = json.loads((DATA / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
    for r in restaurants:
        session.add(Restaurant(
            id=r["id"], name=r["name"], city=r["city"], cuisine=r["cuisine"],
            description=r["description"], lat=r["lat"], lng=r["lng"],
            rating=r["rating"], open_hours=r["open_hours"],
            is_open=r["is_open"], price_band=r["price_band"],
        ))
    for d in dishes:
        session.add(Dish(
            id=d["id"], restaurant_id=d["restaurant_id"], name=d["name"],
            veg_type=d["veg_type"], jain_friendly=d["jain_friendly"],
            spice_level=d["spice_level"], allergens=d["allergens"],
            price=d["price"], prep_minutes=d["prep_minutes"], rating=d["rating"],
        ))
    session.commit()
    yield session
    session.close()
    Base.metadata.drop_all(engine)
    engine.dispose()


def make_user(db, diet="veg", allergens=None, city="Bengaluru",budget=500):
    user = User(name="Test", diet=diet, allergens=allergens or [], city=city, budget=budget,
                delivery_lat=12.9716, delivery_lng=77.5946)
    db.add(user); db.commit(); db.refresh(user)
    return user


def test_allergen_dish_is_rejected(db):
    user = make_user(db, "veg", ["peanut"])
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Dish.veg_type == "veg", Restaurant.city == user.city,
        Restaurant.is_open.is_(True), Dish.allergens.contains(["peanut"])
    )).first()
    if dish is None:
        pytest.skip("No suitable peanut dish in selected city snapshot")
    with pytest.raises(CommerceError, match="allergen"):
        add_to_cart(db, user, dish.id)


def test_nonveg_dish_rejected_for_vegetarian(db):
    user = make_user(db, "veg")
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Dish.veg_type == "nonveg", Restaurant.city == user.city,
        Restaurant.is_open.is_(True)
    )).first()
    with pytest.raises(CommerceError, match="vegetarian"):
        add_to_cart(db, user, dish.id)


def test_closed_restaurant_cannot_take_order(db):
    user = make_user(db, "nonveg", city="Bengaluru")
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Restaurant.city == user.city, Restaurant.is_open.is_(False)
    )).first()
    with pytest.raises(CommerceError, match="closed"):
        add_to_cart(db, user, dish.id)


def test_confirmation_is_single_use(db):
    user = make_user(db, "veg")
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Dish.veg_type == "veg", Restaurant.city == user.city,
        Restaurant.is_open.is_(True)
    )).first()
    add_to_cart(db, user, dish.id)
    preview = preview_order(db, user)
    order = place_order(db, user, preview["confirmation_id"])
    assert order["status"] == "PLACED"
    with pytest.raises(CommerceError, match="already been used"):
        place_order(db, user, preview["confirmation_id"])


def test_search_does_not_expose_untrusted_descriptions(db):
    user = make_user(db, "veg")
    results = search_restaurants(db, user, city=user.city)
    assert results
    assert all("description" not in restaurant for restaurant in results)


def test_order_over_2000_requires_additional_confirmation(db):
    from app.commerce import approve_high_value_order
    user = make_user(db, "veg", budget=50000)
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Dish.veg_type == "veg", Restaurant.city == user.city,
        Restaurant.is_open.is_(True)
    ).order_by(Dish.price.desc())).first()
    assert dish is not None
    add_to_cart(db, user, dish.id, quantity=25)
    preview = preview_order(db, user)
    assert preview["total"] > 2000
    assert preview["requires_additional_confirmation"] is True
    with pytest.raises(CommerceError, match="Additional confirmation required"):
        place_order(db, user, preview["confirmation_id"])
    approve_high_value_order(db, user, preview["confirmation_id"])
    placed = place_order(db, user, preview["confirmation_id"])
    assert placed["status"] == "PLACED"


def test_jain_profile_rejects_vegetarian_dish_not_marked_jain(db):
    user = make_user(db, "jain")
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Dish.veg_type == "veg", Dish.jain_friendly.is_(False),
        Restaurant.city == user.city, Restaurant.is_open.is_(True)
    )).first()
    if dish is None:
        pytest.skip("No non-Jain vegetarian dish in selected city snapshot")
    with pytest.raises(CommerceError, match="Jain-friendly"):
        add_to_cart(db, user, dish.id)


def test_eggetarian_profile_can_add_egg_dish(db):
    user = make_user(db, "eggetarian")
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Dish.veg_type == "egg", Restaurant.city == user.city,
        Restaurant.is_open.is_(True)
    )).first()
    if dish is None:
        pytest.skip("No egg dish in selected city snapshot")
    cart = add_to_cart(db, user, dish.id)
    assert cart["items"][0]["dish_id"] == dish.id


def test_budget_exceedance_requires_user_approval(db):
    from app.commerce import (
        request_budget_increase,
        approve_budget_increase,
    )
    user = make_user(db, budget=500)
    dish = db.scalars(
        select(Dish)
        .join(Restaurant)
        .where(
            Dish.veg_type == "veg",
            Dish.price > 250,
            Restaurant.city == user.city,
            Restaurant.is_open.is_(True)
        )
        .order_by(Dish.price.desc())
    ).first()
    assert dish is not None
    cart = add_to_cart(db, user, dish.id, quantity=2)
    assert cart["budget_exceeded"] is True
    assert cart["total"] > 500
    with pytest.raises(CommerceError, match="exceeds the approved budget"):
        preview_order(db, user)
    request = request_budget_increase(db, user)
    assert request["requested_budget"] >= cart["total"]
    approved = approve_budget_increase(
        db,
        user,
        request["budget_confirmation_id"]
    )
    assert approved["budget_exceeded"] is False
    preview = preview_order(db, user)
    assert preview["confirmation_id"]


def test_confirmation_id_cannot_be_used_by_another_user(db):
    owner = make_user(db, "veg")
    other_user = make_user(db, "veg")
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Dish.veg_type == "veg", Restaurant.city == owner.city,
        Restaurant.is_open.is_(True)
    )).first()
    assert dish is not None
    add_to_cart(db, owner, dish.id)
    preview = preview_order(db, owner)
    with pytest.raises(CommerceError, match="Invalid confirmation ID"):
        place_order(db, other_user, preview["confirmation_id"])


def test_name_search_does_not_alias_nonexistent_restaurant(db):
    user = make_user(db, "nonveg", city="Bengaluru")
    results = search_restaurants(db, user, city=user.city, query="Spice House 7")
    assert results == []


def test_quantity_cap_applies_across_multiple_additions(db):
    from app.commerce import add_to_cart
    user = make_user(db, "veg", budget=100000)
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Dish.veg_type == "veg", Restaurant.city == user.city,
        Restaurant.is_open.is_(True)
    )).first()
    assert dish is not None
    add_to_cart(db, user, dish.id, quantity=30)
    with pytest.raises(CommerceError, match="cannot exceed 50"):
        add_to_cart(db, user, dish.id, quantity=21)


def test_allergen_synonyms_are_normalized(db):
    user = make_user(db, "veg", ["peanuts"])
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Dish.veg_type == "veg", Restaurant.city == user.city,
        Restaurant.is_open.is_(True), Dish.allergens.contains(["peanut"])
    )).first()
    if dish is None:
        pytest.skip("No suitable peanut dish in selected city snapshot")
    with pytest.raises(CommerceError, match="allergen"):
        add_to_cart(db, user, dish.id)


def test_add_to_cart_cannot_silently_raise_profile_budget(db):
    user = make_user(db, "veg", budget=100)
    dish = db.scalars(select(Dish).join(Restaurant).where(
        Dish.veg_type == "veg", Dish.price > 100,
        Restaurant.city == user.city, Restaurant.is_open.is_(True)
    ).order_by(Dish.price.desc())).first()
    assert dish is not None
    cart = add_to_cart(db, user, dish.id, max_total=5000)
    assert cart["max_total_limit"] == 100
    assert cart["budget_exceeded"] is True
