from __future__ import annotations
import math
import os
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import Restaurant, User


def city_center(db: Session, city: str) -> tuple[float, float]:
    rows = db.execute(select(Restaurant.lat, Restaurant.lng).where(Restaurant.city == city)).all()
    if not rows:
        # Fallback centers are only used before/without seeded coordinates.
        fallback = {
            "Bengaluru": (12.9716, 77.5946), "Mumbai": (19.0760, 72.8777),
            "Delhi": (28.6139, 77.2090), "Hyderabad": (17.3850, 78.4867),
            "Chennai": (13.0827, 80.2707), "Pune": (18.5204, 73.8567),
        }
        return fallback.get(city, (0.0, 0.0))
    return (sum(x[0] for x in rows) / len(rows), sum(x[1] for x in rows) / len(rows))


def user_coordinates(db: Session, user: User) -> tuple[float, float]:
    if user.delivery_lat is not None and user.delivery_lng is not None:
        return user.delivery_lat, user.delivery_lng
    return city_center(db, user.city)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def delivery_eta_minutes(db: Session, restaurant: Restaurant, user: User, prep_minutes: int) -> tuple[int, float, int]:
    lat, lng = user_coordinates(db, user)
    distance = haversine_km(restaurant.lat, restaurant.lng, lat, lng)
    speed = max(1.0, float(os.getenv("AVERAGE_DELIVERY_SPEED_KMH", "20")))
    travel = math.ceil((distance / speed) * 60)
    return prep_minutes + travel, distance, travel
