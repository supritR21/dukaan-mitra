"""The offline provider keeps the assistant usable without an API key."""

import asyncio

import pytest

from app.modules.assistant.providers import MockProvider


@pytest.mark.parametrize(
    ("spoken", "kinds", "language"),
    [
        ("I sold 5 kg of rice for ₹300", ["sale"], "en"),
        ("Maine 5 kg chawal ₹300 mein becha", ["sale"], "hinglish"),
        ("मैंने 5 किलो चावल ₹300 में बेचा", ["sale"], "hi"),
        ("How much did I sell today?", ["sales_summary"], "en"),
        ("Which product made the most profit this month?", ["top_product"], "en"),
        ("Is mahine meri dukaan ka sabse profitable product kaunsa hai?", ["top_product"], "hinglish"),
        ("What is running low in stock?", ["low_stock"], "en"),
        ("I paid ₹800 to my milk supplier", ["supplier_payment"], "en"),
        ("Ramesh ne ₹700 ka samaan udhaar liya aur ₹200 purana udhaar chukaya",
         ["credit_charge", "credit_repayment"], "hinglish"),
    ],
)
def test_mock_extracts_business_intents(spoken, kinds, language):
    batch = asyncio.run(MockProvider().extract(spoken, [], ["Rice", "Milk"]))
    assert batch.language == language
    assert [intent.kind for intent in batch.intents] == kinds
    if kinds == ["sale"]:
        assert batch.intents[0].items[0].name.lower() == "rice"
        assert batch.intents[0].items[0].quantity == 5
    if kinds == ["supplier_payment"]:
        assert batch.intents[0].supplier_name == "milk"
