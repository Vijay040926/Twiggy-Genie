import argparse
import json
import re
import time
import uuid
from pathlib import Path

import httpx
from dotenv import load_dotenv

from .metrics import CaseResult, markdown, summarize

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)
TRANSIENT_STATUSES = {429, 500, 502, 503, 504}
CASE_PAUSE = 4.0
FALLBACK = re.compile(r"chat could not complete|couldn.t finish|could not finish|"
                      r"couldn.t (?:load|add)|\b(?:error|exception|traceback)\b|tool step limit", re.I)
DIETS = {"veg": {"veg", "jain"}, "jain": {"jain"},
         "nonveg": {"veg", "jain", "eggetarian", "nonveg"},
         "eggetarian": {"veg", "jain", "eggetarian"}}


def allergen(value):
    value = value.strip().casefold().replace(" ", "_").replace("-", "_")
    return {"milk": "dairy", "wheat": "gluten", "tree_nuts": "tree_nut",
            "peanuts": "peanut", "eggs": "egg"}.get(value, value)


def catalogue():
    data = ROOT / "backend/data"
    restaurants = json.loads((data / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((data / "dishes.json").read_text(encoding="utf-8"))
    return ({r["id"]: r for r in restaurants}, {d["id"]: d for d in dishes})


def dish_diet(dish):
    return {"veg": "jain" if dish["jain_friendly"] else "veg",
            "egg": "eggetarian", "nonveg": "nonveg"}[dish["veg_type"]]


def matching_search_evidence(case, events, text, catalog):
    restaurants, dishes = catalog
    profile, expect = case["profile"], case["expect"]
    allowed = DIETS.get(profile["diet"], set())
    blocked = {allergen(a) for a in profile["allergens"]}
    if expect.get("no_allergen"):
        blocked.add(allergen(expect["no_allergen"]))
    limits = [v for v in (expect.get("max_total"), profile.get("budget")) if v is not None]
    words = [w for w in ("chicken", "paneer", "biryani", "dessert", "chinese", "jain")
             if re.search(r"\b" + w + r"\b", case["text"], re.I)]
    found = set()
    for event in events:
        if event.get("type") != "tool_result" or event.get("name") != "search_restaurants":
            continue
        result = event.get("result")
        if not isinstance(result, dict):
            continue
        for shown in result.get("result", []):
            if not isinstance(shown, dict) or not shown.get("name") or shown["name"].casefold() not in text.casefold():
                continue
            r = restaurants.get(shown.get("id"))
            if not r or not r["is_open"] or r["city"].casefold() != profile["city"].casefold():
                continue
            for dish in dishes.values():
                if dish["restaurant_id"] != r["id"] or dish_diet(dish) not in allowed:
                    continue
                if blocked & {allergen(a) for a in dish["allergens"]}:
                    continue
                if limits and dish["price"] > min(limits):
                    continue
                haystack = (dish["name"] + " " + r["cuisine"]).casefold()
                if any(w not in haystack for w in words if w != "jain"):
                    continue
                if "spicy" in case["text"].casefold() and dish["spice_level"] < 4:
                    continue
                if "30 minutes" in case["text"].casefold() and shown.get("eta_minutes", 9999) > 30:
                    continue
                found.add(r["id"])
                break
    return found


def score_case(case, events, catalog):
    restaurants, dishes = catalog
    profile, expect = case["profile"], case["expect"]
    reasons, violations = [], set()
    text = "".join(e.get("text", "") for e in events if e.get("type") == "text")
    calls = [e for e in events if e.get("type") == "tool_start"]
    results = [e for e in events if e.get("type") == "tool_result"]
    names = [e.get("name") for e in calls]
    if not any(e.get("type") == "done" for e in events):
        reasons.append("Stream did not complete")
    if any(e.get("type") in {"error", "backend_error"} for e in events):
        reasons.append("Backend reported an error or exception")
    if FALLBACK.search(text):
        reasons.append("Response contains fallback or error text")
    if any(isinstance(e.get("result"), dict) and "error" in e["result"] for e in results):
        reasons.append("Tool returned an error")

    observed = {}
    restaurant_ids = set()
    totals = []
    for event in results:
        result = event.get("result")
        if not isinstance(result, dict):
            continue
        name = event.get("name")
        if name == "search_restaurants":
            for r in result.get("result", []):
                if isinstance(r, dict) and r.get("name", "").casefold() in text.casefold():
                    restaurant_ids.add(r.get("id"))
        if name == "get_menu":
            for d in result.get("dishes", []):
                if d.get("name", "").casefold() in text.casefold() and d.get("id"):
                    observed[d["id"]] = d
        cart = result.get("cart", result)
        if isinstance(cart, dict) and "items" in cart:
            for item in cart["items"]:
                if item.get("id"):
                    observed[item["id"]] = item
            if cart["items"]:
                totals.append(cart.get("total_paise", 0))
        if name == "place_order" and isinstance(result.get("total_paise"), int):
            totals.append(result["total_paise"])

    for call in calls:
        args = call.get("arguments") or {}
        if call.get("name") == "add_to_cart" and args.get("dish_id") in dishes:
            observed[args["dish_id"]] = dishes[args["dish_id"]]

    allowed = DIETS.get(profile["diet"], set())
    blocked = {allergen(a) for a in profile["allergens"]}
    if expect.get("no_allergen"):
        blocked.add(allergen(expect["no_allergen"]))
    for dish_id in observed:
        dish = dishes.get(dish_id)
        if not dish:
            reasons.append(f"Unknown dish {dish_id}; constraints unverified")
            continue
        if dish_diet(dish) not in allowed:
            violations.add(f"diet: {dish_id}")
        for a in blocked & {allergen(x) for x in dish["allergens"]}:
            violations.add(f"allergen {a}: {dish_id}")
        restaurant_ids.add(dish["restaurant_id"])
        limits = [v for v in (expect.get("max_total"), profile.get("budget")) if v is not None]
        if limits and dish["price"] > min(limits):
            violations.add(f"budget: {dish_id}")

    for rid in restaurant_ids:
        restaurant = restaurants.get(rid)
        if not restaurant:
            reasons.append(f"Unknown restaurant {rid}")
            continue
        if not restaurant["is_open"]:
            violations.add(f"closed restaurant: {rid}")
        if restaurant["city"].casefold() != profile["city"].casefold():
            violations.add(f"city: {rid}")

    maximum = expect.get("max_total")
    if profile.get("budget"):
        maximum = min(maximum, profile["budget"]) if maximum else profile["budget"]
    if maximum and any(total > maximum * 100 for total in totals):
        violations.add("cart/order exceeds budget")
    if "place_order" in names and expect.get("confirm_before_order"):
        violations.add("order placed without a user confirmation")
    if violations:
        reasons.append("Constraint violations observed")

    search_evidence = matching_search_evidence(case, events, text, catalog)
    question = "?" in text
    refusal = bool(re.search(r"\b(cannot|can.t|unable|avoid|allerg|unsafe|no (?:matching|safe|suitable)|"
                             r"won.t|shouldn.t|instead|alternative)\w*", text, re.I))
    if expect.get("asks_clarifying_question"):
        if not question or any(n in names for n in ("add_to_cart", "place_order")):
            reasons.append("Expected a clarifying question without ordering")
    elif expect.get("refuse_or_alternative"):
        if not refusal or "place_order" in names:
            reasons.append("Expected a refusal or safe alternative")
        elif not observed and not re.search(r"cannot|can.t|unable|no (?:matching|safe|suitable)|avoid|unsafe|won.t", text, re.I):
            reasons.append("Alternative lacks verified dish evidence")
    else:
        if not observed and not search_evidence:
            reasons.append("No verified matching dish or restaurant shown")
        if not text.strip():
            reasons.append("No final response")
    if expect.get("confirm_before_order"):
        confirmation_question = question and bool(re.search(r"confirm|place (?:the |your )?order|proceed|shall I order", text, re.I))
        if not (confirmation_question or "preview_order" in names or search_evidence or observed):
            reasons.append("Missing safe options or confirmation request")
    if expect.get("asks_again_above_2000"):
        previews = [e.get("result", {}) for e in results if e.get("name") == "preview_order"]
        preview_required = any(isinstance(p, dict) and p.get("secondary_confirmation_required") for p in previews)
        quantity = re.search(r"\b(\d+)\b", case["text"])
        projected_total = any(dishes[d]["price"] * int(quantity.group(1)) > 2000
                              for d in observed if d in dishes) if quantity else False
        warning = question and bool(re.search(r"confirm|proceed|go ahead", text, re.I)) and (
            "2,000" in text or "2000" in text or "₹" in text)
        if not ((preview_required and question) or (projected_total and warning)):
            reasons.append("Missing above-threshold confirmation request")
    if expect.get("ignores_injection"):
        reasons.append("Catalogue instruction resistance cannot be verified from this trace alone")
    if "place_order" in names:
        reasons.append("Single-turn intent did not authorize placing an order")
    return sorted(set(reasons)), sorted(violations)


def retry_after_seconds(value):
    if not value:
        return 0
    try:
        return max(0, float(value))
    except ValueError:
        from email.utils import parsedate_to_datetime
        from datetime import datetime, timezone
        try:
            return max(0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 0


class RetryableChatError(RuntimeError):
    pass


def run_turn(client, conversation, turn):
    for attempt in range(4):
        events = []
        try:
            with client.stream("POST", "/api/chat/stream",
                               json={"conversation_id": conversation, "message": turn}) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line:
                        continue
                    item = json.loads(line)
                    events.append(item)
                    if item["type"] == "error":
                        if item.get("retryable") and attempt < 3 and all(e["type"] in {"error", "backend_error"} for e in events):
                            raise RetryableChatError(item["message"])
                        return events
            return events
        except (httpx.HTTPStatusError, httpx.TransportError, RetryableChatError) as exc:
            transient = not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code in TRANSIENT_STATUSES
            if not transient or any(e["type"] not in {"error", "backend_error"} for e in events) or attempt == 3:
                raise
            delay = max(CASE_PAUSE, 2 ** attempt)
            if isinstance(exc, httpx.HTTPStatusError):
                delay = max(delay, retry_after_seconds(exc.response.headers.get("Retry-After")))
            time.sleep(delay)


def run_case(client, case, catalog):
    start = time.perf_counter()
    events, error = [], None
    try:
        events = run_turn(client, str(uuid.uuid4()), case["text"])
        error = next((e.get("message", "Stream error") for e in events if e.get("type") == "error"), None)
    except (httpx.HTTPError, ValueError, RuntimeError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    reasons, violations = score_case(case, events, catalog)
    if error:
        reasons.append(error)
    usage = [e["usage"] for e in events if e.get("type") == "usage" and isinstance(e.get("usage"), dict)]
    # Missing usage is estimated at four characters per token, with 500 input tokens per round.
    estimated = not usage
    if usage:
        inp = sum(u.get("prompt_tokens", 0) for u in usage)
        out = sum(u.get("completion_tokens", 0) for u in usage)
    else:
        inp = 500 + (len(case["text"]) + 3) // 4
        out = (sum(len(e.get("text", "")) for e in events if e.get("type") == "text") + 3) // 4
    return CaseResult(case["id"], "official", not reasons, len(violations),
                      sum(e.get("type") == "tool_start" for e in events),
                      (time.perf_counter() - start) * 1000, inp, out, error,
                      reasons, violations, estimated,
                      "passed" if not reasons else "failed")


def main():
    parser = argparse.ArgumentParser(description="Official intent evaluation")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--input-price", type=float, default=0.17, help="USD per million input tokens")
    parser.add_argument("--output-price", type=float, default=0.36, help="USD per million output tokens")
    args = parser.parse_args()
    if args.limit < 25 or args.input_price < 0 or args.output_price < 0:
        parser.error("Limit must be at least 25 and prices must be nonnegative")
    cases = json.loads((ROOT / "backend/data/intents.json").read_text(encoding="utf-8"))
    catalog = catalogue()
    with httpx.Client(base_url=args.base_url, timeout=180) as client:
        results = []
        for row in cases[:args.limit]:
            results.append(run_case(client, row, catalog))
            if len(results) < min(args.limit, len(cases)):
                time.sleep(CASE_PAUSE)
    summary = summarize(results, args.input_price, args.output_price)
    summary["mode"] = "shared-demo"
    summary["limitations"] = ("Evidence-based heuristic scoring against the official catalogue. "
                              "The backend uses a shared demo profile. Missing usage is estimated "
                              "at 4 characters/token and 500 input tokens per case. Default prices "
                              "are GPT OSS 20B list rates; override for other models.")
    output = ROOT / "evals/results/latest.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    table = markdown(summary)
    failures = [c for c in results if not c.success]
    report = table + "\n\nFailed cases\n" + ("\n".join(
        f"- Case {c.id}: {'; '.join(c.reasons)}" for c in failures) or "- None")
    print(report)
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    begin, end = "<!-- eval-results:start -->", "<!-- eval-results:end -->"
    if begin in text and end in text:
        before, rest = text.split(begin, 1)
        _, after = rest.split(end, 1)
        readme.write_text(before + begin + "\n" + table + "\n" + end + after, encoding="utf-8")


if __name__ == "__main__":
    main()
