import json
import math
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from backend.app.database import Base, SessionLocal, engine
from backend.app.models import Dish, Restaurant

DATA = Path(__file__).resolve().parents[1] / "data"
CITY_CENTRES = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}


def distance_km(row):
    lat1, lon1 = map(math.radians, CITY_CENTRES[row["city"]])
    lat2, lon2 = map(math.radians, (row["lat"], row["lng"]))
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return round(6371 * 2 * math.asin(min(1, math.sqrt(a))), 2)


def restaurant_record(row):
    return Restaurant(**row, distance_km=distance_km(row))


def dish_record(row):
    diet = {"veg": "jain" if row["jain_friendly"] else "veg",
            "egg": "eggetarian", "nonveg": "nonveg"}[row["veg_type"]]
    spice = row["spice_level"]
    if not 0 <= spice <= 5:
        raise ValueError(f"Invalid spice level for {row['id']}: {spice}")
    return Dish(id=row["id"], restaurant_id=row["restaurant_id"], name=row["name"],
                diet=diet, spice_level="mild" if spice <= 1 else "medium" if spice <= 3 else "hot",
                spice_score=spice, rating=row["rating"], allergens=row["allergens"],
                prep_minutes=row["prep_minutes"], price_paise=int(Decimal(str(row["price"])) * 100),
                description="")


def seed():
    restaurants = json.loads((DATA / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
    Base.metadata.create_all(engine)
    with SessionLocal.begin() as db:
        if db.scalar(select(Restaurant.id).limit(1)) is not None:
            raise RuntimeError("Catalogue already exists. Use a fresh database to seed.")
        db.add_all(restaurant_record(row) for row in restaurants)
        db.flush()
        db.add_all(dish_record(row) for row in dishes)
    return len(restaurants), len(dishes)


if __name__ == "__main__":
    restaurants, dishes = seed()
    print(f"Seeded {restaurants} restaurants and {dishes} dishes")
