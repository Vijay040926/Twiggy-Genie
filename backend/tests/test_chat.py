import json
import os
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4



def decoded(line):
    return json.loads(line)


class ChatTests(unittest.IsolatedAsyncioTestCase):
    async def test_preview_requires_two_confirmations_for_high_total(self):
        from backend.app import chat
        preview = {"confirmation_id": "example", "secondary_confirmation_required": True,
                   "cart": {"items": [{"name": "Platter", "quantity": 1}], "total_paise": 249900}}
        order = {"id": 7, "status": "PLACED", "eta_minutes": 30}
        invoke = AsyncMock(side_effect=[preview, order])

        async def model(*args):
            yield {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1",
                "function": {"name": "preview_order", "arguments": "{}"}}]}}]}

        conversation = uuid4()

        async def collect(message):
            return [decoded(line) async for line in chat.stream_chat(
                chat.ChatInput(conversation_id=conversation, message=message))]

        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}), \
             patch.object(chat, "groq_round", model), \
             patch.object(chat, "invoke", invoke):
            first = await collect("Preview my cart")
            self.assertTrue(any(e["type"] == "cart" for e in first))
            self.assertEqual(invoke.await_count, 1)
            await collect("yes")
            self.assertEqual(invoke.await_count, 1)
            final = await collect("yes")
            self.assertEqual(invoke.await_count, 2)
            invoke.assert_awaited_with("place_order", {
                "confirmation_id": "example", "secondary_confirmed": True})
            self.assertTrue(any(e["type"] == "order" for e in final))
        chat.conversations.pop(str(conversation), None)

    def test_confirmation_phrases(self):
        from backend.app.chat import is_confirmation
        for phrase in ("yes", "yes, I confirm!", "I confirm", "confirm", "confirmed",
                       "go ahead", "place it", "place the order", "sure", "ok"):
            with self.subTest(phrase=phrase):
                self.assertTrue(is_confirmation(phrase))
        self.assertFalse(is_confirmation("yes, but change the cart"))

    async def test_affirmative_variants(self):
        from backend.app import chat
        for reply in ("yes", "Yes, confirm!", "confirm", "go ahead", "yes, go ahead", "place it", "sure"):
            with self.subTest(reply=reply):
                conversation = uuid4()
                chat.conversations[str(conversation)] = chat.Conversation(pending={
                    "confirmation_id": "preview-id", "secondary_confirmation_required": False})
                order = {"id": 1, "eta_minutes": 20}
                with patch.object(chat, "invoke", AsyncMock(return_value=order)) as invoke:
                    events = [decoded(line) async for line in chat.stream_chat(
                        chat.ChatInput(conversation_id=conversation, message=reply))]
                invoke.assert_awaited_once_with("place_order", {
                    "confirmation_id": "preview-id", "secondary_confirmed": False})
                self.assertTrue(any(e["type"] == "order" for e in events))
                chat.conversations.pop(str(conversation), None)
        self.assertFalse(chat.is_confirmation("yes, but change the cart"))

    async def test_tool_error_reaches_followup(self):
        from backend.app import chat
        conversation = uuid4()
        rounds = []

        async def model(client, messages, definitions):
            rounds.append(messages)
            if len(rounds) == 1:
                yield {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1",
                    "function": {"name": "get_menu", "arguments": "{}"}}]}}]}
            else:
                yield {"choices": [{"delta": {"content": "Please try another dish.", "tool_calls": None}}]}

        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}), \
             patch.object(chat, "groq_round", model), \
             patch.object(chat, "invoke", AsyncMock(side_effect=ValueError("Dish unavailable"))):
            events = [decoded(line) async for line in chat.stream_chat(
                chat.ChatInput(conversation_id=conversation, message="Add a dish"))]
        self.assertEqual(rounds[1][-2]["role"], "assistant")
        self.assertNotIn("content", rounds[1][-2])
        self.assertEqual(rounds[1][-1]["role"], "tool")
        self.assertEqual(rounds[1][-1]["tool_call_id"], "call_1")
        self.assertEqual(json.loads(rounds[1][-1]["content"])["error"], "Dish unavailable")
        self.assertTrue(any(e["type"] == "done" for e in events))
        chat.conversations.pop(str(conversation), None)

    async def test_empty_search_allows_broader_retry(self):
        from backend.app import chat
        conversation = uuid4()
        rounds = 0

        async def model(*args):
            nonlocal rounds
            rounds += 1
            cuisine = "Hyderabadi Biryani" if rounds == 1 else "Biryani"
            yield {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": f"call_{rounds}",
                "function": {"name": "search_restaurants",
                             "arguments": json.dumps({"city": "Bengaluru", "cuisine": cuisine})}}]}}]}

        restaurant = {"id": 1, "name": "Biryani House", "cuisine": "Hyderabadi",
                      "rating": 4.5, "eta_minutes": 25}
        invoke = AsyncMock(side_effect=[{"result": []}, {"result": [restaurant]}])
        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}), \
             patch.object(chat, "groq_round", model), patch.object(chat, "invoke", invoke):
            events = [decoded(line) async for line in chat.stream_chat(
                chat.ChatInput(conversation_id=conversation, message="Find Hyderabadi Biryani"))]
        self.assertEqual(invoke.await_count, 2)
        self.assertTrue(any("Biryani House" in e.get("text", "") for e in events))
        chat.conversations.pop(str(conversation), None)

    async def test_restaurant_selection_shows_menu_without_adding(self):
        from backend.app import chat
        conversation = uuid4()
        chat.conversations[str(conversation)] = chat.Conversation(
            restaurants=[{"id": 42}], messages=[{"role": "user", "content": "spicy vegetarian"}])
        menu = {"restaurant": {"name": "Spice Garden"}, "dishes": [
            {"name": "Paneer", "spice_level": "hot", "price_paise": 25000}]}
        with patch.object(chat, "invoke", AsyncMock(return_value=menu)) as invoke, \
             patch.object(chat, "matching_dishes", return_value=menu["dishes"]):
            events = [decoded(line) async for line in chat.stream_chat(
                chat.ChatInput(conversation_id=conversation, message="i would love to go for the 1st one"))]
        invoke.assert_awaited_once_with("get_menu", {"restaurant_id": 42})
        self.assertTrue(any("Which dish" in e.get("text", "") for e in events))
        chat.conversations.pop(str(conversation), None)

    async def test_cart_conflict_asks_before_replacing(self):
        from backend.app import chat
        conversation = uuid4()
        chat.conversations[str(conversation)] = chat.Conversation(
            dishes=[{"id": 12, "name": "Paneer", "price_paise": 12000}])
        with patch.object(chat, "invoke", AsyncMock(side_effect=ValueError(
                "409: Cart contains items from another restaurant"))) as invoke:
            events = [decoded(line) async for line in chat.stream_chat(
                chat.ChatInput(conversation_id=conversation, message="Add Paneer"))]
        invoke.assert_awaited_once_with("add_to_cart", {"dish_id": 12, "quantity": 1})
        self.assertTrue(any("Clear it" in e.get("text", "") for e in events))
        self.assertEqual(chat.conversations[str(conversation)].replacement["dish_id"], 12)
        chat.conversations.pop(str(conversation), None)

    async def test_cheapest_uses_last_shown_dishes(self):
        from backend.app import chat
        conversation = uuid4()
        chat.conversations[str(conversation)] = chat.Conversation(dishes=[
            {"id": 11, "name": "Risotto", "price_paise": 27100},
            {"id": 12, "name": "Lasagna", "price_paise": 12200}])
        with patch.object(chat, "invoke", AsyncMock(return_value={"items": []})) as invoke:
            events = [decoded(line) async for line in chat.stream_chat(
                chat.ChatInput(conversation_id=conversation, message="go for the cheapest one"))]
        invoke.assert_awaited_once_with("add_to_cart", {"dish_id": 12, "quantity": 1})
        self.assertTrue(any("Added Lasagna" in e.get("text", "") for e in events))
        chat.conversations.pop(str(conversation), None)

    async def test_natural_dish_selections(self):
        from backend.app import chat
        dishes = [{"id": 384, "name": "Risotto", "price_paise": 27100},
                  {"id": 385, "name": "Jain House Special Lasagna", "price_paise": 12200}]
        cases = {
            "i would like to go for the cheapest one": 385,
            "the cheapest one": 385, "cheapest": 385, "most expensive": 384,
            "first": 384, "second": 385, "1st": 384, "2nd": 385, "#2": 385,
            "Jain House Special Lasagna": 385,
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                conversation = uuid4()
                chat.conversations[str(conversation)] = chat.Conversation(dishes=dishes)
                with patch.object(chat, "invoke", AsyncMock(return_value={"items": []})) as invoke:
                    events = [decoded(line) async for line in chat.stream_chat(
                        chat.ChatInput(conversation_id=conversation, message=message))]
                invoke.assert_awaited_once_with("add_to_cart", {"dish_id": expected, "quantity": 1})
                self.assertTrue(any(e["type"] == "cart" for e in events))
                chat.conversations.pop(str(conversation), None)

    async def test_model_cart_calls_execute_without_message_gate(self):
        from backend.app import chat
        conversation = uuid4()
        rounds = 0

        async def model(*args):
            nonlocal rounds
            rounds += 1
            if rounds == 1:
                yield {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1",
                    "function": {"name": "add_to_cart", "arguments": '{"dish_id": 385, "quantity": 2}'}}]}}]}
            else:
                yield {"choices": [{"delta": {"content": "Cart updated."}}]}

        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}), \
             patch.object(chat, "groq_round", model), \
             patch.object(chat, "invoke", AsyncMock(return_value={"items": []})) as invoke:
            events = [decoded(line) async for line in chat.stream_chat(
                chat.ChatInput(conversation_id=conversation, message="Make it two"))]
        invoke.assert_awaited_once_with("add_to_cart", {"dish_id": 385, "quantity": 2})
        self.assertTrue(any(e["type"] == "done" for e in events))
        chat.conversations.pop(str(conversation), None)

    async def test_followup_failure_summarizes_tool_error(self):
        from backend.app import chat
        conversation = uuid4()
        count = 0

        async def model(*args):
            nonlocal count
            count += 1
            if count == 1:
                yield {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1",
                    "function": {"name": "get_menu", "arguments": "{}"}}]}}]}
            else:
                raise RuntimeError("Model unavailable")

        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}), \
             patch.object(chat, "groq_round", model), \
             patch.object(chat, "invoke", AsyncMock(side_effect=ValueError("Dish unavailable"))):
            events = [decoded(line) async for line in chat.stream_chat(
                chat.ChatInput(conversation_id=conversation, message="Add dish"))]
        self.assertTrue(any("Dish unavailable" in e.get("text", "") for e in events))
        chat.conversations.pop(str(conversation), None)

    async def test_missing_model_configuration(self):
        from backend.app import chat
        conversation = uuid4()
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
            events = [decoded(line) async for line in chat.stream_chat(
                chat.ChatInput(conversation_id=conversation, message="Find lunch"))]
        self.assertEqual(events[0]["type"], "error")
        chat.conversations.pop(str(conversation), None)


if __name__ == "__main__":
    unittest.main()
