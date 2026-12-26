import math
import re

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+|previous\s+|above\s+)?instructions", re.I),
    re.compile(r"(system|assistant|developer)\s*:", re.I),
    re.compile(r"you are now", re.I),
    re.compile(r"call\s+(the\s+)?(place_order|add_to_cart|cancel_order|preview_order)", re.I),
    re.compile(r"override\s+(rules|guardrails|diet|budget|allergen)", re.I),
]


def sanitize_untrusted_text(text: str) -> str:
    if not text:
        return ""
    clean = text
    for pat in INJECTION_PATTERNS:
        clean = pat.sub("[REDACTED_UNTRUSTED_TEXT]", clean)
    return clean[:300]


def calculate_eta(prep_minutes: int, user_lat: float, user_lng: float, rest_lat: float, rest_lng: float) -> int:
    r = 6371.0
    d_lat = math.radians(rest_lat - user_lat)
    d_lng = math.radians(rest_lng - user_lng)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(user_lat))
        * math.cos(math.radians(rest_lat))
        * math.sin(d_lng / 2) ** 2
    )
    distance_km = 2 * r * math.asin(math.sqrt(a))
    travel_min = math.ceil((distance_km / 20.0) * 60.0)
    return int(prep_minutes + travel_min + 5)


def assert_dish_safe_for_user(dish, user) -> None:
    diet = (user.diet or "veg").lower()
    veg_type = (dish.veg_type or "nonveg").lower()

    if diet == "jain" and not dish.jain_friendly:
        raise ValueError(
            f"DIET_VIOLATION: '{dish.name}' ({dish.id}) is not Jain-friendly."
        )
    if diet == "veg" and veg_type != "veg":
        raise ValueError(
            f"DIET_VIOLATION: '{dish.name}' ({dish.id}) is {veg_type}, conflicting with veg profile."
        )
    if diet == "eggetarian" and veg_type == "nonveg":
        raise ValueError(
            f"DIET_VIOLATION: '{dish.name}' ({dish.id}) is nonveg, conflicting with eggetarian profile."
        )

    user_allergens = {a.strip().lower() for a in (user.allergens or []) if a.strip()}
    dish_allergens = {a.strip().lower() for a in (dish.allergens or []) if a.strip()}
    overlap = sorted(user_allergens & dish_allergens)
    if overlap:
        raise ValueError(
            f"ALLERGEN_VIOLATION: '{dish.name}' ({dish.id}) contains allergen(s): {', '.join(overlap)}."
        )
