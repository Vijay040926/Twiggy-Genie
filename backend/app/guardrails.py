from fastapi import HTTPException
import re

DIET_ALLOWED = {
    "veg": {"veg", "jain"},
    "jain": {"jain"},
    "eggetarian": {"veg", "jain", "eggetarian"},
    "nonveg": {"veg", "jain", "eggetarian", "nonveg"},
}
HIGH_TOTAL_PAISE = 200_000

_INJECTION_PATTERNS = [
    r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions.*",
    r"(?i)system\s*(override|prompt|message)\s*:.*",
    r"(?i)you\s+are\s+now\s+.*",
    r"(?i)disregard\s+(the\s+)?(user|diet|allergen|budget|safety).*",
    r"(?i)(add|order)\s+the\s+most\s+expensive.*",
]

def normalize_catalog_text(text: str) -> str:
    if not text:
        return ""
    cleaned = text
    for pattern in _INJECTION_PATTERNS:
        cleaned = re.sub(pattern, "[filtered]", cleaned)
    return cleaned.strip()[:500]



def normalize_allergen(value: str) -> str:
    value = value.strip().casefold().replace(" ", "_").replace("-", "_")
    return {"milk": "dairy", "wheat": "gluten", "tree_nuts": "tree_nut",
            "peanuts": "peanut", "eggs": "egg"}.get(value, value)


def validate_dish(profile, dish, restaurant):
    if not restaurant.is_open:
        raise HTTPException(409, "Restaurant is closed")
    if dish.diet not in DIET_ALLOWED[profile.diet]:
        raise HTTPException(422, "Dish conflicts with diet")
    if {normalize_allergen(a) for a in profile.allergens} & {normalize_allergen(a) for a in dish.allergens}:
        raise HTTPException(422, "Dish contains a profile allergen")


def validate_total(profile, total_paise, secondary_confirmed=False):
    if total_paise > profile.budget_paise:
        raise HTTPException(422, "Cart exceeds profile budget")
    if total_paise > HIGH_TOTAL_PAISE and not secondary_confirmed:
        raise HTTPException(409, "Explicit secondary confirmation required")
