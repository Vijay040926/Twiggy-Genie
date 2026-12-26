import re

from .database import SessionLocal
from .demo import demo_user_id
from .guardrails import DIET_ALLOWED, normalize_allergen
from .models import Profile


def restaurant_choice(message, restaurants):
    if not restaurants:
        return None
    match = re.search(r"\b(first|second|third|fourth|fifth|[1-9](?:st|nd|rd|th))\s+(?:one|restaurant|option)\b", message, re.I)
    if match:
        word = match.group(1).lower()
        index = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}.get(word)
        index = index or int(re.match(r"\d+", word).group())
        if 1 <= index <= len(restaurants):
            return restaurants[index - 1]["id"]
    return None


def matching_dishes(dishes, messages):
    with SessionLocal.begin() as db:
        profile = db.get(Profile, demo_user_id(db))
        allowed = set(DIET_ALLOWED[profile.diet])
        allergens = {normalize_allergen(a) for a in profile.allergens}
        budget = profile.budget_paise
    spice = None
    for message in messages:
        if message.get("role") != "user":
            continue
        text = message.get("content", "").lower()
        if re.search(r"\bjain\b", text):
            allowed &= {"jain"}
        elif re.search(r"\b(vegetarian|veg)\b", text):
            allowed &= DIET_ALLOWED["veg"]
        elif re.search(r"\beggetarian\b", text):
            allowed &= DIET_ALLOWED["eggetarian"]
        for allergen in ("peanut", "milk", "egg", "wheat", "soy", "shellfish", "tree nut"):
            if allergen in text:
                allergens.add(normalize_allergen(allergen))
        match = re.search(r"(?:under|below|up to|budget(?: of)?)\s*₹?\s*(\d[\d,]*)", text)
        if match:
            budget = min(budget, int(match.group(1).replace(",", "")) * 100)
        if re.search(r"\b(mild|milder|less spicy)\b", text):
            spice = "mild"
        elif re.search(r"\bmedium(?: spicy)?\b", text):
            spice = "medium"
        elif re.search(r"\b(spicy|hot)\b", text):
            spice = "hot"
    return [dish for dish in dishes
            if dish["diet"] in allowed and dish["price_paise"] <= budget
            and not allergens.intersection(normalize_allergen(a) for a in dish["allergens"])
            and (spice is None or dish["spice_level"].lower() == spice)]


def dish_choice(message, dishes):
    if not dishes:
        return None
    text = message.casefold().strip(" .!?,")
    text = re.sub(r"^(?:please\s+)?(?:(?:i would|i'd) (?:like|love) to\s+)?"
                  r"(?:go for|add|choose|pick|i choose|i want|i would like|i'd like)\s+", "", text)
    text = re.sub(r"\s+please$", "", text).strip()
    if text in {"the cheapest one", "cheapest one", "the cheapest", "cheapest"}:
        return min(dishes, key=lambda d: d["price_paise"])
    if text in {"the most expensive one", "most expensive one", "the most expensive", "most expensive"}:
        return max(dishes, key=lambda d: d["price_paise"])
    ordinal = re.fullmatch(r"(?:the\s+)?#?(first|second|third|fourth|fifth|\d+(?:st|nd|rd|th)?)(?:\s+one)?", text)
    if ordinal:
        word = ordinal.group(1)
        index = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}.get(word)
        if index is None:
            index = int(re.match(r"\d+", word).group())
        return dishes[index - 1] if 1 <= index <= len(dishes) else None
    return next((d for d in dishes if d["name"].casefold() == text), None)


def menu_text(menu):
    name = menu["restaurant"]["name"]
    dishes = menu["dishes"]
    if not dishes:
        return f"No dishes at {name} match your constraints. Would you like to change a preference?"
    rows = ["| # | Dish | Spice | Price |", "|---:|---|---|---:|"]
    for i, dish in enumerate(dishes, 1):
        name_cell = dish["name"].replace("|", " ")
        rows.append(f'| {i} | {name_cell} | {dish["spice_level"]} | ₹{dish["price_paise"] / 100:,.2f} |')
    return f"Matching dishes at {name}:\n\n" + "\n".join(rows) + "\n\nWhich dish would you like to add?"


def restaurant_text(restaurants):
    if not restaurants:
        return "No restaurants match your search. Would you like to change a filter?"
    rows = ["| # | Restaurant | Cuisine | Rating | ETA (min) |", "|---:|---|---|---:|---:|"]
    for i, r in enumerate(restaurants, 1):
        name = r["name"].replace("|", " ")
        cuisine = r["cuisine"].replace("|", " ")
        rows.append(f'| {i} | {name} | {cuisine} | {r["rating"]} | {r.get("eta_minutes", "—")} |')
    return "\n".join(rows) + "\n\nWhich restaurant would you like to explore?"


def compact_menu(menu, dishes):
    restaurant = {k: menu["restaurant"].get(k) for k in ("id", "name")}
    fields = ("id", "name", "diet", "allergens", "spice_level", "price_paise")
    return {"restaurant": restaurant, "dishes": [{k: d[k] for k in fields if k in d} for d in dishes[:8]]}
