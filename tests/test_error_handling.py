import unittest
from unittest.mock import AsyncMock, patch

import httpx

import app


class DefinitionErrorHandlingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.api_key = app.API_KEY
        app.API_KEY = "test-key"
        app.cache.data.clear()

    async def asyncTearDown(self):
        app.API_KEY = self.api_key
        app.cache.data.clear()

    async def test_malformed_dictionary_response_is_rejected(self):
        response = httpx.Response(200, json={"results": "not-a-list"})

        with patch.object(app.client, "get", AsyncMock(return_value=response)):
            with self.assertRaises(app.Fail) as raised:
                await app.fetch_entry("eng", "hello")

        self.assertEqual(raised.exception.status, 502)
        self.assertIn("invalid response", raised.exception.msg.lower())

    async def test_dictionary_timeout_has_a_distinct_error(self):
        with patch.object(
            app.client,
            "get",
            AsyncMock(side_effect=httpx.ReadTimeout("timed out")),
        ):
            with self.assertRaises(app.Fail) as raised:
                await app.fetch_entry("eng", "hello")

        self.assertEqual(raised.exception.status, 504)
        self.assertIn("took too long", raised.exception.msg.lower())

class SuggestionValidationTests(unittest.IsolatedAsyncioTestCase):
    async def test_unknown_language_returns_no_suggestions(self):
        result = await app.api_suggest("hel", "unknown")
        self.assertEqual(result, {"suggestions": []})


if __name__ == "__main__":
    unittest.main()
