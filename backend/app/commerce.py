from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session, joinedload
from app.models import (
    User, Restaurant, Dish, Cart, CartItem, Order, OrderItem, OrderConfirmation, BudgetConfirmation,
    utcnow,
)
from app.geo import delivery_eta_minutes
from app.normalization import normalize_allergens

VALID_DIETS = {"veg", "jain", "eggetarian", "nonveg"}


class CommerceError(Exception):
    """Expected business-rule failure, safe to show to an end user."""


def dish_rejection_reason(user: User, dish: Dish) -> str | None:
    diet = (user.diet or "veg").lower()
    if diet == "veg" and dish.veg_type != "veg":
        return "This dish does not meet the vegetarian profile."
    if diet == "jain" and not (dish.veg_type == "veg" and dish.jain_friendly):
        return "This dish is not marked Jain-friendly."
    if diet == "eggetarian" and dish.veg_type not in {"veg", "egg"}:
        return "This dish does not meet the eggetarian profile."
    blocked = normalize_allergens(user.allergens or [])
    present = normalize_allergens(dish.allergens or [])
    matched = sorted(blocked.intersection(present))
    if matched:
        return "Dish contains a restricted allergen: " + ", ".join(matched)
    return None


def get_cart(db: Session, user: User, create: bool = True) -> Cart | None:
    cart = db.scalars(select(Cart).options(joinedload(Cart.items).joinedload(CartItem.dish)).where(Cart.user_id == user.id)).unique().first()
    if cart is None and create:
        cart = Cart(user_id=user.id)
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return cart


def cart_total(cart: Cart) -> float:
    return round(sum(item.dish.price * item.quantity for item in cart.items), 2)


def cart_payload(db: Session, cart: Cart | None) -> dict:
    if cart is None:
        return {
            "items": [],
            "total": 0,
            "restaurant": None,
            "max_total_limit": None,
            "budget_exceeded": False,
            "over_budget_by": 0,
        }
    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    items = []
    for item in cart.items:
        dish = item.dish
        items.append({
            "dish_id": dish.id, "name": dish.name, "quantity": item.quantity,
            "unit_price": dish.price, "line_total": round(dish.price * item.quantity, 2),
            "veg_type": dish.veg_type, "jain_friendly": dish.jain_friendly,
            "allergens": dish.allergens, "spice_level": dish.spice_level,
        })
    total = cart_total(cart)
    budget_limit = cart.max_total_limit
    budget_exceeded = (
        budget_limit is not None
        and total > budget_limit
    )
    return {
        "restaurant": {"id": restaurant.id, "name": restaurant.name, "city": restaurant.city} if restaurant else None,
        "items": items,
        "total": total,
        "max_total_limit": budget_limit,
        "budget_exceeded": budget_exceeded,
        "over_budget_by": (
            round(total - budget_limit, 2)
            if budget_exceeded
            else 0
        ),
    }



def search_restaurants(
    db: Session, user: User, city: str | None = None, cuisine: str | None = None,
    min_rating: float = 0, max_dish_price: float | None = None,
    max_eta_minutes: int | None = None, spice_level_min: int | None = None,
    open_only: bool = True, limit: int = 20, query: str | None = None,
    veg_type: str | None = None,
) -> list[dict]:
    target_city = city or user.city
    # The saved default budget is a recommendation/search ceiling unless the user supplies an explicit per-request amount.
    effective_max_price = max_dish_price if max_dish_price is not None else user.budget
    stmt = select(Restaurant).where(Restaurant.city.ilike(target_city))
    if query and query.strip():
        stmt = stmt.where(Restaurant.name.ilike(f"%{query.strip()}%"))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if min_rating:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    restaurants = db.scalars(stmt.order_by(Restaurant.rating.desc()).limit(120)).all()
    results = []
    for restaurant in restaurants:
        dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id)).all()
        safe = []
        for dish in dishes:
            if dish_rejection_reason(user, dish):
                continue
            if veg_type and dish.veg_type != veg_type:
                continue
            if effective_max_price is not None and dish.price > effective_max_price:
                continue
            if spice_level_min is not None and dish.spice_level < spice_level_min:
                continue
            safe.append(dish)
        if not safe:
            continue
        best = min(safe, key=lambda d: d.prep_minutes)
        eta, distance, travel = delivery_eta_minutes(db, restaurant, user, best.prep_minutes)
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue
        results.append({
            "id": restaurant.id, "name": restaurant.name, "city": restaurant.city,
            "cuisine": restaurant.cuisine, "rating": restaurant.rating,
            "is_open": restaurant.is_open, "open_hours": restaurant.open_hours,
            "price_band": restaurant.price_band, "delivery_eta_minutes": eta,
            "distance_km": round(distance, 2), "travel_minutes": travel,
            "matching_dish_count": len(safe),
            "sample_dishes": [{"id": d.id, "name": d.name, "price": d.price,
                               "spice_level": d.spice_level, "prep_minutes": d.prep_minutes}
                              for d in sorted(safe, key=lambda d: d.rating, reverse=True)[:3]],
            # Deliberately omit description from agent-facing restaurant results.
            # Description text is untrusted and not needed to execute an order.
        })
    results.sort(key=lambda r: (r["delivery_eta_minutes"], -r["rating"]))
    return results[:max(1, min(limit, 50))]


def get_menu(db: Session, user: User, restaurant_id: str) -> dict:
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise CommerceError("Restaurant not found.")
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.name)).all()
    menu = []
    for dish in dishes:
        reason = dish_rejection_reason(user, dish)
        menu.append({
            "id": dish.id, "name": dish.name, "veg_type": dish.veg_type,
            "jain_friendly": dish.jain_friendly, "spice_level": dish.spice_level,
            "allergens": dish.allergens, "price": dish.price,
            "prep_minutes": dish.prep_minutes, "rating": dish.rating,
            "eligible_for_user": reason is None, "ineligibility_reason": reason,
        })
    return {
        "restaurant": {"id": restaurant.id, "name": restaurant.name,
                       "city": restaurant.city, "cuisine": restaurant.cuisine,
                       "rating": restaurant.rating, "is_open": restaurant.is_open,
                       "open_hours": restaurant.open_hours},
        "ordering_allowed": bool(restaurant.is_open),
        "dishes": menu,
    }


def add_to_cart(db: Session, user: User, dish_id: str, quantity: int = 1,
                max_total: float | None = None) -> dict:
    if quantity < 1 or quantity > 50:
        raise CommerceError("Quantity must be between 1 and 50.")
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise CommerceError("Dish not found.")
    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise CommerceError("This restaurant is currently closed and cannot accept orders.")
    reason = dish_rejection_reason(user, dish)
    if reason:
        raise CommerceError(reason)
    cart = get_cart(db, user)
    if cart.restaurant_id and cart.restaurant_id != restaurant.id and cart.items:
        raise CommerceError("Your cart already contains items from another restaurant. Clear it before switching restaurants.")
    cart.restaurant_id = restaurant.id
    current_limit = (
        cart.max_total_limit
        if cart.max_total_limit is not None
        else user.budget
    )
    if max_total is not None:
        if max_total <= 0:
            raise CommerceError("max_total must be greater than zero.")
        # A tool argument cannot silently increase the user's approved budget.
        # A lower explicit per-order cap is safe; raising the cap requires the
        # separate request_budget_increase + approve_budget_increase flow.
        if current_limit is None or float(max_total) < float(current_limit):
            cart.max_total_limit = float(max_total)
        elif cart.max_total_limit is None and current_limit is not None:
            cart.max_total_limit = float(current_limit)
    elif cart.max_total_limit is None and user.budget is not None:
        cart.max_total_limit = float(user.budget)
    existing = next((x for x in cart.items if x.dish_id == dish_id), None)
    if existing:
        if existing.quantity + quantity > 50:
            raise CommerceError("A dish quantity cannot exceed 50 in one cart.")
        existing.quantity += quantity
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity))
    db.commit()
    db.expire_all()
    cart = db.scalars(
        select(Cart)
        .options(joinedload(Cart.items).joinedload(CartItem.dish))
        .where(Cart.id == cart.id)
    ).unique().first()
    return cart_payload(db, cart)



def update_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> dict:
    cart = get_cart(db, user, create=False)
    if cart is None:
        raise CommerceError("Your cart is empty.")
    item = next((x for x in cart.items if x.dish_id == dish_id), None)
    if item is None:
        raise CommerceError("That dish is not in your cart.")
    if quantity > 50:
        raise CommerceError("A dish quantity cannot exceed 50 in one cart.")
    if quantity <= 0:
        db.delete(item)
    else:
        item.quantity = quantity
    db.commit()
    db.expire_all()
    cart = db.scalars(
        select(Cart)
        .options(joinedload(Cart.items).joinedload(CartItem.dish))
        .where(Cart.id == cart.id)
    ).unique().first()

    if cart and not cart.items:
        cart.restaurant_id = None
        cart.max_total_limit = None
        db.commit()
    return cart_payload(db, cart)




def remove_cart_item(db: Session, user: User, dish_id: str) -> dict:
    return update_cart_item(db, user, dish_id, 0)


def view_cart(db: Session, user: User) -> dict:
    cart = get_cart(db, user, create=False)
    return cart_payload(db, cart)


def _cart_snapshot(cart: Cart) -> str:
    parts = sorted([
        {"dish_id": item.dish_id, "quantity": item.quantity,
         "unit_price": float(item.dish.price)}
        for item in cart.items
    ], key=lambda x: x["dish_id"])
    return json.dumps({"restaurant_id": cart.restaurant_id, "items": parts}, sort_keys=True)


def request_budget_increase(
    db: Session,
    user: User,
    requested_limit: float | None = None,
) -> dict:
    cart = get_cart(db, user, create=False)
    if cart is None or not cart.items:
        raise CommerceError("Your cart is empty.")
    total = cart_total(cart)
    current_limit = (
        cart.max_total_limit
        if cart.max_total_limit is not None
        else user.budget
    )
    if total <= current_limit:
        raise CommerceError(
            "The cart is already within the current budget."
        )
    proposed_limit = (
        float(requested_limit)
        if requested_limit is not None
        else float(total)
    )
    if proposed_limit < total:
        raise CommerceError(
            "The proposed budget must cover the cart total."
        )
    if proposed_limit <= current_limit:
        raise CommerceError(
            "The proposed budget must exceed the current budget."
        )
    confirmation_id = secrets_token_id()
    row = BudgetConfirmation(
        id=confirmation_id,
        user_id=user.id,
        cart_snapshot=_cart_snapshot(cart),
        current_limit=current_limit,
        requested_limit=proposed_limit,
        expires_at=utcnow() + timedelta(minutes=5),
    )
    db.add(row)
    db.commit()
    return {
        "budget_confirmation_id": confirmation_id,
        "current_budget": current_limit,
        "requested_budget": proposed_limit,
        "cart_total": total,
        "expires_in_seconds": 300,
        "message": (
            f"Your cart exceeds your current budget. "
            f"User approval is required to increase it to "
            f"₹{proposed_limit:.2f}."
        ),
    }


def approve_budget_increase(
    db: Session,
    user: User,
    confirmation_id: str,
) -> dict:
    approval = db.get(
        BudgetConfirmation,
        confirmation_id
    )
    if approval is None or approval.user_id != user.id:
        raise CommerceError("Invalid budget confirmation.")
    if approval.used_at is not None:
        raise CommerceError("Budget confirmation already used.")
    if _is_expired(approval.expires_at):
        raise CommerceError("Budget confirmation expired.")
    cart = get_cart(db, user, create=False)
    if cart is None or not cart.items:
        raise CommerceError("Your cart is empty.")
    if _cart_snapshot(cart) != approval.cart_snapshot:
        raise CommerceError(
            "Your cart changed. Request a new budget approval."
        )
    if cart.max_total_limit != approval.current_limit:
        raise CommerceError("The existing budget has changed.")
    total = cart_total(cart)
    if approval.requested_limit < total:
        raise CommerceError(
            "The approved budget does not cover the current cart."
        )
    cart.max_total_limit = approval.requested_limit
    approval.used_at = utcnow()
    db.commit()
    return {
        **cart_payload(db, get_cart(db, user, create=False)),
        "budget_increased": True,
        "message": "Your new budget has been approved.",
    }


def preview_order(db: Session, user: User) -> dict:
    cart = get_cart(db, user, create=False)
    if cart is None or not cart.items:
        raise CommerceError("Your cart is empty. Add an item before previewing an order.")
    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise CommerceError("The restaurant is closed and cannot accept this order.")
    for item in cart.items:
        reason = dish_rejection_reason(user, item.dish)
        if reason:
            raise CommerceError(f"Cart validation failed for {item.dish.name}: {reason}")
    total = cart_total(cart)
    if cart.max_total_limit is not None and total > cart.max_total_limit:
        raise CommerceError(
            "Your cart exceeds the approved budget. "
            "Request and complete a budget increase approval "
            "before generating the order preview."
        )
    max_prep = max(item.dish.prep_minutes for item in cart.items)
    eta, distance, travel = delivery_eta_minutes(db, restaurant, user, max_prep)
    confirmation_id = secrets_token_id()
    expires = utcnow() + timedelta(minutes=5)
    row = OrderConfirmation(
        id=confirmation_id, user_id=user.id, cart_snapshot=_cart_snapshot(cart),
        total=total, expires_at=expires,
    )
    db.add(row)
    db.commit()
    return {
        "confirmation_id": confirmation_id,
        "expires_in_seconds": 300,
        "restaurant": {"id": restaurant.id, "name": restaurant.name},
        "items": cart_payload(db, cart)["items"],
        "subtotal": total,
        "total": total,
        "currency": "INR",
        "delivery_eta_minutes": eta,
        "distance_km": round(distance, 2),
        "travel_minutes": travel,
        "requires_additional_confirmation": total > 2000,
        "message": ("This order exceeds ₹2,000 and needs an additional confirmation." if total > 2000
                    else "Review the order and wait for the user's explicit confirmation before placing it."),
    }


def secrets_token_id() -> str:
    import secrets
    return secrets.token_urlsafe(32)


def _is_expired(value: datetime) -> bool:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value <= utcnow()


def approve_high_value_order(db: Session, user: User, confirmation_id: str) -> dict:
    confirmation = db.get(OrderConfirmation, confirmation_id)
    if confirmation is None or confirmation.user_id != user.id:
        raise CommerceError("Invalid confirmation ID.")
    if confirmation.used_at is not None:
        raise CommerceError("This confirmation ID has already been used.")
    if _is_expired(confirmation.expires_at):
        raise CommerceError("This confirmation ID has expired. Preview the order again.")

    cart = get_cart(db, user, create=False)
    if cart is None or not cart.items:
        raise CommerceError("Your cart is empty. Preview the order again.")
    if _cart_snapshot(cart) != confirmation.cart_snapshot:
        raise CommerceError("Your cart changed after preview. Generate a new order preview.")

    total = cart_total(cart)
    if total <= 2000:
        raise CommerceError("Additional confirmation is only required for orders above ₹2,000.")
    if round(total, 2) != round(confirmation.total, 2):
        raise CommerceError("The order total changed after preview. Generate a new preview.")

    confirmation.high_value_approved_at = utcnow()
    db.commit()
    return {
        "approved": True,
        "confirmation_id": confirmation_id,
        "message": "High-value order approval recorded.",
    }


def place_order(db: Session, user: User, confirmation_id: str) -> dict:
    confirmation = db.get(OrderConfirmation, confirmation_id)
    if confirmation is None or confirmation.user_id != user.id:
        raise CommerceError("Invalid confirmation ID.")
    if confirmation.used_at is not None:
        raise CommerceError("This confirmation ID has already been used.")
    if _is_expired(confirmation.expires_at):
        raise CommerceError("This confirmation ID has expired. Preview the order again.")
    cart = get_cart(db, user, create=False)
    if cart is None or not cart.items:
        raise CommerceError("Your cart is empty. Preview the order again.")
    if _cart_snapshot(cart) != confirmation.cart_snapshot:
        raise CommerceError("Your cart changed after preview. Generate a new order preview.")
    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise CommerceError("The restaurant is closed and cannot accept this order.")
    total = cart_total(cart)
    if round(total, 2) != round(confirmation.total, 2):
        raise CommerceError("The order total changed after preview. Generate a new preview.")
    if total > 2000 and confirmation.high_value_approved_at is None:
        raise CommerceError("Additional confirmation required for orders above ₹2,000.")
    if total <= 2000 and confirmation.high_value_approved_at is not None:
        # A high-value approval must not be reused after the order is changed.
        raise CommerceError("The order no longer matches its high-value approval. Generate a new preview.")
    for item in cart.items:
        reason = dish_rejection_reason(user, item.dish)
        if reason:
            raise CommerceError(f"Cart validation failed for {item.dish.name}: {reason}")
    max_prep = max(item.dish.prep_minutes for item in cart.items)
    eta, _, _ = delivery_eta_minutes(db, restaurant, user, max_prep)
    order = Order(
        user_id=user.id, restaurant_id=restaurant.id, status="PLACED", total=total,
        eta_minutes=eta, delivery_address=user.address,
    )
    db.add(order)
    db.flush()
    for item in cart.items:
        db.add(OrderItem(
            order_id=order.id, dish_id=item.dish.id, dish_name=item.dish.name,
            veg_type=item.dish.veg_type, allergens=item.dish.allergens,
            unit_price=item.dish.price, quantity=item.quantity,
        ))
    confirmation.used_at = utcnow()
    for item in list(cart.items):
        db.delete(item)
    cart.restaurant_id = None
    cart.max_total_limit = None
    db.commit()
    return {
        "order_id": order.id, "status": order.status,
        "restaurant": restaurant.name, "total": total,
        "delivery_eta_minutes": eta,
        "message": "Order placed successfully. Use track_order to follow its status.",
    }


def _simulated_status(order: Order) -> str:
    # The brief supplies no real delivery partner. This accelerated simulator is configurable.
    stages = [int(x.strip()) for x in os.getenv("ORDER_SIMULATOR_SECONDS", "5,15,30,75").split(",")]
    stages = (stages + [5, 15, 30, 75])[:4]
    created = order.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    elapsed = (utcnow() - created).total_seconds()
    if elapsed >= stages[3]: return "DELIVERED"
    if elapsed >= stages[2]: return "OUT_FOR_DELIVERY"
    if elapsed >= stages[1]: return "PREPARING"
    if elapsed >= stages[0]: return "ACCEPTED"
    return "PLACED"


def track_order(db: Session, user: User, order_id: str) -> dict:
    order = db.scalars(select(Order).options(joinedload(Order.items)).where(and_(Order.id == order_id, Order.user_id == user.id))).unique().first()
    if order is None:
        raise CommerceError("Order not found for this user.")
    if order.status not in {"CANCELLED", "DELIVERED"}:
        order.status = _simulated_status(order)
        order.updated_at = utcnow()
        db.commit()
    restaurant = db.get(Restaurant, order.restaurant_id)
    return {
        "order_id": order.id, "status": order.status,
        "restaurant": restaurant.name if restaurant else None,
        "total": order.total, "delivery_eta_minutes": order.eta_minutes,
        "items": [{"dish_id": x.dish_id, "name": x.dish_name,
                   "quantity": x.quantity, "unit_price": x.unit_price} for x in order.items],
    }


def cancel_order(db: Session, user: User, order_id: str) -> dict:
    order = db.scalar(select(Order).where(and_(Order.id == order_id, Order.user_id == user.id)))
    if order is None:
        raise CommerceError("Order not found for this user.")
    order.status = _simulated_status(order)
    if order.status not in {"PLACED", "ACCEPTED"}:
        raise CommerceError("This order can no longer be cancelled because preparation or delivery has started.")
    order.status = "CANCELLED"
    order.updated_at = utcnow()
    db.commit()
    return {"order_id": order.id, "status": order.status, "message": "Order cancelled successfully."}


def reorder_order(db: Session, user: User, order_id: str) -> dict:
    """Rebuild a previous order in the user's cart after revalidating current rules."""
    order = db.scalars(
        select(Order)
        .options(joinedload(Order.items))
        .where(and_(Order.id == order_id, Order.user_id == user.id))
    ).unique().first()
    if order is None:
        raise CommerceError("Order not found for this user.")

    restaurant = db.get(Restaurant, order.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise CommerceError("The original restaurant is currently closed.")

    cart = get_cart(db, user, create=True)
    if cart.items:
        raise CommerceError("Clear your current cart before reordering a previous order.")

    current_dishes: list[tuple[Dish, int]] = []
    for previous_item in order.items:
        dish = db.get(Dish, previous_item.dish_id)
        if dish is None or dish.restaurant_id != restaurant.id:
            raise CommerceError(
                f"{previous_item.dish_name} is no longer available in the original menu."
            )
        reason = dish_rejection_reason(user, dish)
        if reason:
            raise CommerceError(
                f"Cannot reorder {dish.name}: {reason}"
            )
        current_dishes.append((dish, previous_item.quantity))

    cart.restaurant_id = restaurant.id
    if cart.max_total_limit is None:
        cart.max_total_limit = float(user.budget)

    for dish, quantity in current_dishes:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity))

    db.commit()
    db.expire_all()
    refreshed = db.scalars(
        select(Cart)
        .options(joinedload(Cart.items).joinedload(CartItem.dish))
        .where(Cart.id == cart.id)
    ).unique().first()
    return cart_payload(db, refreshed)


def get_usual_orders(
    db: Session,
    user: User,
    restaurant_name: str | None = None,
    limit: int = 5,
) -> dict:
    query = (
        select(
            Restaurant.id.label("restaurant_id"),
            Restaurant.name.label("restaurant"),
            OrderItem.dish_id,
            OrderItem.dish_name,
            func.count(Order.id).label("order_count"),
            func.sum(OrderItem.quantity).label("total_quantity"),
        )
        .join(OrderItem, OrderItem.order_id == Order.id)
        .join(Restaurant, Restaurant.id == Order.restaurant_id)
        .where(
            Order.user_id == user.id,
            Order.status != "CANCELLED",
        )
        .group_by(
            Restaurant.id,
            Restaurant.name,
            OrderItem.dish_id,
            OrderItem.dish_name,
        )
        .order_by(func.count(Order.id).desc())
        .limit(max(1, min(limit, 20)))
    )

    if restaurant_name and restaurant_name.strip():
        query = query.where(
            Restaurant.name.ilike(f"%{restaurant_name.strip()}%")
        )

    rows = db.execute(query).all()
    items = [
        {
            "restaurant_id": row.restaurant_id,
            "restaurant": row.restaurant,
            "dish_id": row.dish_id,
            "dish_name": row.dish_name,
            "order_count": int(row.order_count),
            "total_quantity": int(row.total_quantity or 0),
        }
        for row in rows
    ]
    return {"count": len(items), "items": items}