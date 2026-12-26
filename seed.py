import json
from pathlib import Path
from app.db import Dish, Restaurant, SessionLocal, init_db

DATA_DIR = Path(__file__).parent / "data"


def seed():
    init_db()
    db = SessionLocal()
    try:
        restaurants = json.loads((DATA_DIR / "restaurants.json").read_text(encoding="utf-8"))
        dishes = json.loads((DATA_DIR / "dishes.json").read_text(encoding="utf-8"))

        for r in restaurants:
            db.merge(Restaurant(
                id=r["id"],
                name=r["name"],
                city=r["city"],
                cuisine=r["cuisine"],
                description=r.get("description", ""),
                lat=float(r["lat"]),
                lng=float(r["lng"]),
                rating=float(r.get("rating", 4.0)),
                open_hours=r.get("open_hours", "09:00-23:00"),
                is_open=bool(r.get("is_open", True)),
                price_band=int(r.get("price_band", 2)),
            ))

        for d in dishes:
            allergens = d.get("allergens", [])
            if isinstance(allergens, str):
                allergens = [a.strip() for a in allergens.split(";") if a.strip()]
            db.merge(Dish(
                id=d["id"],
                restaurant_id=d["restaurant_id"],
                name=d["name"],
                veg_type=d["veg_type"],
                jain_friendly=bool(d.get("jain_friendly", False)),
                spice_level=int(d.get("spice_level", 2)),
                allergens=allergens,
                price=int(d["price"]),
                prep_minutes=int(d.get("prep_minutes", 20)),
                rating=float(d.get("rating", 4.0)),
            ))

        db.commit()
        print(f"Seeded {len(restaurants)} restaurants and {len(dishes)} dishes into SQLite.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
