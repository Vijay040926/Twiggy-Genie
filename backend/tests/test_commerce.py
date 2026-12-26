import json
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

TEMP = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(TEMP.name) / "test.db").as_posix()

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app import commerce
from backend.app.database import SessionLocal
from backend.app.main import app
from backend.app.models import Dish, OrderPreview, Profile, Restaurant, User, utcnow
from backend.app.order_simulator import advance_orders
from backend.scripts.seed import seed


class CommerceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        seed()
        cls.client = TestClient(app, base_url="http://localhost:8000")
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        from backend.app.database import engine
        engine.dispose()
        TEMP.cleanup()

    def test_catalogue_and_filters(self):
        response = self.client.get("/api/restaurants", params={"city": "Bengaluru", "veg": True, "max_price_paise": 30000})
        self.assertEqual(response.status_code, 200)
        restaurants = response.json()
        self.assertTrue(restaurants)
        self.assertTrue(all(r["is_open"] and r["city"] == "Bengaluru" for r in restaurants))
        menu = self.client.get(f"/api/restaurants/{restaurants[0]['id']}/menu")
        self.assertEqual(len(menu.json()["dishes"]), 25)

    def test_cuisine_search_matches_menu_and_restaurant_text(self):
        for term in ("mYsOrE MaSaLa DoSa", "biryani", "Chaat Hub"):
            with self.subTest(term=term):
                response = self.client.get("/api/restaurants", params={"city": "Bengaluru", "cuisine": term})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json())
        response = self.client.get("/api/restaurants", params={"city": "Bengaluru", "cuisine": "unlisted food xyz"})
        self.assertEqual(response.json(), [])

    def test_clear_cart(self):
        restaurants = self.client.get("/api/restaurants", params={"city": "Bengaluru"}).json()
        dish = self.client.get(f"/api/restaurants/{restaurants[0]['id']}/menu").json()["dishes"][0]
        added = self.client.post("/api/cart/items", json={"dish_id": dish["id"], "quantity": 2})
        self.assertEqual(added.status_code, 200)
        cleared = self.client.delete("/api/cart")
        self.assertEqual(cleared.status_code, 200)
        self.assertEqual(cleared.json()["items"], [])
        self.assertEqual(cleared.json()["total_paise"], 0)
        self.assertGreater(cleared.json()["version"], added.json()["version"])

    def test_order_flow(self):
        restaurants = self.client.get("/api/restaurants", params={"city": "Bengaluru"}).json()
        dish = self.client.get(f"/api/restaurants/{restaurants[0]['id']}/menu").json()["dishes"][0]
        response = self.client.post("/api/cart/items", json={"dish_id": dish["id"]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.post("/api/orders", json={"confirmation_id": "missing"}).status_code, 409)
        preview = self.client.post("/api/orders/preview").json()
        self.assertEqual(preview["eta_minutes"], restaurants[0]["eta_minutes"])
        placed = self.client.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})
        self.assertEqual(placed.status_code, 200)
        order_id = placed.json()["id"]
        self.assertEqual(placed.json()["eta_minutes"], preview["eta_minutes"])
        self.assertEqual(placed.json()["status"], "PLACED")
        self.assertEqual(self.client.get("/api/cart").json()["items"], [])
        with SessionLocal.begin() as db:
            from backend.app.models import Order
            order = db.get(Order, order_id)
            order.created_at = utcnow() - timedelta(seconds=8)
            advance_orders(db)
            self.assertEqual(order.status, "PLACED")
            order.created_at = utcnow() - timedelta(minutes=2)
            advance_orders(db)
        self.assertEqual(self.client.get(f"/api/orders/{order_id}").json()["status"], "DELIVERED")

    def test_food_constraints(self):
        with SessionLocal() as db:
            user = User()
            db.add(user)
            db.flush()
            profile = Profile(user_id=user.id, diet="veg", allergens=["peanut"], city="Bengaluru",
                              budget_paise=500000, address="Test")
            db.add(profile)
            db.flush()
            restaurant = db.scalar(select(Restaurant).where(Restaurant.city == "Bengaluru", Restaurant.is_open.is_(True)))
            dish = db.scalar(select(Dish).where(Dish.restaurant_id == restaurant.id, Dish.diet == "veg"))
            dish.allergens = ["peanut"]
            from fastapi import HTTPException
            with self.assertRaises(HTTPException):
                commerce.add_to_cart(db, user.id, dish.id)
            dish.allergens = []
            dish.diet = "nonveg"
            with self.assertRaises(HTTPException):
                commerce.add_to_cart(db, user.id, dish.id)
            dish.diet = "veg"
            restaurant.is_open = False
            with self.assertRaises(HTTPException):
                commerce.add_to_cart(db, user.id, dish.id)

    def test_expensive_order_requires_second_confirmation(self):
        from fastapi import HTTPException
        with SessionLocal() as db:
            user = User()
            db.add(user)
            db.flush()
            db.add(Profile(user_id=user.id, diet="nonveg", allergens=[], city="Bengaluru",
                           budget_paise=1000000, address="Test"))
            db.flush()
            dish = db.scalar(select(Dish).join(Restaurant).where(
                Restaurant.city == "Bengaluru", Restaurant.is_open.is_(True), Dish.price_paise > 200000))
            if dish is None:
                dish = db.scalar(select(Dish).join(Restaurant).where(
                    Restaurant.city == "Bengaluru", Restaurant.is_open.is_(True)))
                dish.price_paise = 249900
            commerce.add_to_cart(db, user.id, dish.id)
            preview = commerce.preview_order(db, user.id)
            self.assertTrue(preview["secondary_confirmation_required"])
            with self.assertRaises(HTTPException):
                commerce.place_order(db, user.id, preview["confirmation_id"])
            self.assertEqual(commerce.place_order(db, user.id, preview["confirmation_id"], True)["status"], "PLACED")

    def test_mcp_menu_call(self):
        response = self.client.post("/mcp", headers={"Accept": "application/json, text/event-stream"},
                                    json={"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                          "params": {"name": "get_menu", "arguments": {"restaurant_id": "R001"}}})
        self.assertEqual(response.status_code, 200)
        payload = next(line[6:] for line in response.text.splitlines() if line.startswith("data: "))
        result = json.loads(payload)["result"]
        self.assertFalse(result.get("isError", False))
        self.assertEqual(len(result["structuredContent"]["dishes"]), 25)

    def test_mcp_tool_listing(self):
        response = self.client.post("/mcp", headers={"Accept": "application/json, text/event-stream"},
                                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual(response.status_code, 200)
        payload = next(line[6:] for line in response.text.splitlines() if line.startswith("data: "))
        names = {tool["name"] for tool in json.loads(payload)["result"]["tools"]}
        self.assertEqual(names, {"search_restaurants", "get_menu", "add_to_cart", "view_cart",
                                 "preview_order", "place_order", "track_order", "cancel_order"})


if __name__ == "__main__":
    unittest.main()
