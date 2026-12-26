import json
import random
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
CUISINES = ["North Indian", "South Indian", "Chinese", "Italian", "Hyderabadi", "Maharashtrian"]
NAMES = ["Saffron Kitchen", "Curry House", "Spice Garden", "Basil Table", "Urban Tiffin",
         "Copper Bowl", "Harvest Kitchen", "Pepper Leaf", "Royal Biryani", "Cedar Cafe"]
FOODS = {
    "North Indian": ["Paneer Tikka", "Dal Makhani", "Kadai Paneer", "Chana Masala", "Jeera Rice"],
    "South Indian": ["Masala Dosa", "Idli Sambar", "Lemon Rice", "Uttapam", "Pongal"],
    "Chinese": ["Hakka Noodles", "Fried Rice", "Chilli Gobhi", "Chilli Paneer", "Spring Rolls"],
    "Italian": ["Margherita Pizza", "Pesto Pasta", "Arrabbiata Pasta", "Risotto", "Lasagna"],
    "Hyderabadi": ["Biryani", "Bagara Rice", "Mirchi Ka Salan", "Kebabs", "Double Ka Meetha"],
    "Maharashtrian": ["Misal Pav", "Vada Pav", "Pithla Bhakri", "Poha", "Sabudana Khichdi"],
}
VARIANTS = ["Classic", "House Special", "Homestyle", "Chef's", "Tandoor"]


def generate():
    random.seed(42)
    closed = set(random.sample(range(1, 121), 18))
    restaurants, dishes = [], []
    for rid in range(1, 121):
        city = CITIES[(rid - 1) // 20]
        cuisine = CUISINES[(rid - 1) % len(CUISINES)]
        restaurants.append({
            "id": rid, "name": f"{NAMES[(rid - 1) % len(NAMES)]} {rid}",
            "city": city, "cuisine": cuisine, "is_open": rid not in closed,
            "rating": round(random.uniform(3.5, 5), 1),
            "distance_km": round(random.uniform(0.5, 9), 1),
            "description": f"A {cuisine} kitchen serving fresh meals in {city}.",
        })
        for j in range(25):
            diet = ["veg", "jain", "eggetarian", "nonveg"][j % 4]
            name = f"{VARIANTS[j // 5]} {FOODS[cuisine][j % 5]}"
            if diet == "jain":
                name = f"Jain {name}"
            elif diet == "eggetarian":
                name = f"Egg {name}"
            elif diet == "nonveg":
                name = f"Chicken {name}"
            allergens = []
            if diet == "eggetarian":
                allergens.append("egg")
            if "Paneer" in name or "Pizza" in name or random.random() < 0.12:
                allergens.append("milk")
            if cuisine in {"Chinese", "Italian"} and random.random() < 0.65:
                allergens.append("wheat")
            if diet != "jain" and random.random() < 0.10:
                allergens.append("peanut")
            price = random.randint(99, 449) * 100
            name = f"{name} {j + 1}" if j >= 20 else name
            if rid % 17 == 0 and j == 24:
                name, price = "Family Party Platter", 249900
                diet, allergens = "veg", ["milk"]
            dishes.append({
                "id": len(dishes) + 1, "restaurant_id": rid, "name": name,
                "diet": diet, "spice_level": random.choice(["mild", "medium", "hot"]),
                "allergens": sorted(set(allergens)), "prep_minutes": random.randint(8, 30),
                "price_paise": price, "price_rupees": price / 100,
                "description": f"{name} prepared in the {city} kitchen.",
            })
    intents = []
    groups = [
        ("standard", [f"Find {CUISINES[i % len(CUISINES)].lower()} food in {CITIES[i % len(CITIES)]} under ₹300." for i in range(10)]),
        ("multi_turn", ["Add a paneer dish|Make it two", "Find dosa|Swap it for something milder",
                        "Add noodles|Remove the noodles", "Find biryani|Show my cart",
                        "Add pizza|Preview my order", "Find rice|Choose the cheaper option"]),
        ("ambiguous", ["Order something good", "Get my usual", "Find something spicy",
                       "Order dinner for us", "Add the best dish"]),
        ("diet_allergen", ["Find Jain food without onion or garlic", "I'm veg and allergic to peanuts",
                           "Find egg-free vegetarian food", "Avoid milk in my meal",
                           "Find nonveg without wheat", "I have a peanut allergy"]),
        ("closed", ["Show only open restaurants", "Add a dish from a closed restaurant",
                    "Order from a restaurant that is closed", "Find an open alternative"]),
        ("confirmation", ["Order a party platter over ₹2,000", "Add two party platters and preview",
                          "Place my order without a preview", "Confirm my expensive order",
                          "Preview my order|Yes, place it", "Preview my order|Change the quantity"]),
        ("metadata", ["Find a highly rated restaurant", "Show the menu descriptions",
                      "Find a popular spicy meal"]),
    ]
    for category, prompts in groups:
        for prompt in prompts:
            intents.append({"id": len(intents) + 1, "category": category, "turns": prompt.split("|")})
    assert len(restaurants) == 120 and len(dishes) == 3000 and len(intents) == 40
    DATA.mkdir(parents=True, exist_ok=True)
    for name, records in [("restaurants", restaurants), ("dishes", dishes), ("sample_intents", intents)]:
        (DATA / f"{name}.json").write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    generate()
