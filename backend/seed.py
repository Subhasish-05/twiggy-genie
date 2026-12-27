from __future__ import annotations

import json
from pathlib import Path
from sqlalchemy import select
from app.database import SessionLocal, create_tables
from app.models import Restaurant, Dish

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def seed() -> None:
    create_tables()
    restaurants = json.loads((DATA / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
    db = SessionLocal()
    try:
        # Idempotent seeding: update records by their supplied IDs; never create new IDs.
        for r in restaurants:
            row = db.get(Restaurant, r["id"])
            values = dict(
                name=r["name"], city=r["city"], cuisine=r["cuisine"],
                description=r["description"], lat=float(r["lat"]), lng=float(r["lng"]),
                rating=float(r["rating"]), open_hours=r["open_hours"],
                is_open=bool(r["is_open"]), price_band=int(r["price_band"]),
            )
            if row is None:
                row = Restaurant(id=r["id"], **values)
                db.add(row)
            else:
                for key, value in values.items(): setattr(row, key, value)
        db.flush()
        for d in dishes:
            row = db.get(Dish, d["id"])
            values = dict(
                restaurant_id=d["restaurant_id"], name=d["name"],
                veg_type=d["veg_type"], jain_friendly=bool(d["jain_friendly"]),
                spice_level=int(d["spice_level"]),
                allergens=[str(x).lower() for x in d["allergens"]],
                price=float(d["price"]), prep_minutes=int(d["prep_minutes"]),
                rating=float(d["rating"]),
            )
            if row is None:
                row = Dish(id=d["id"], **values)
                db.add(row)
            else:
                for key, value in values.items(): setattr(row, key, value)
        db.commit()
        print(f"Seed complete: {len(restaurants)} restaurants, {len(dishes)} dishes.")
        print("Original restaurant and dish IDs have been preserved.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed()
