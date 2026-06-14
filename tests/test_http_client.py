from __future__ import annotations

import urllib.error
import unittest
from unittest.mock import Mock, patch

from bioagent.integrations.http_client import (
    RateLimiter,
    is_placeholder_email,
    request_json,
    reset_rate_limiters,
)


class HttpClientTests(unittest.TestCase):
    def tearDown(self) -> None:
        reset_rate_limiters()

    def test_request_json_returns_first_success_without_initial_sleep(self) -> None:
        call = Mock(return_value={"ok": True})

        with patch("bioagent.integrations.http_client.time.monotonic", return_value=100.0), patch(
            "bioagent.integrations.http_client.time.sleep"
        ) as sleep:
            result = request_json(call, host="api.example.org", min_interval=0.35)

        self.assertEqual(result, {"ok": True})
        sleep.assert_not_called()

    def test_request_json_retries_retryable_http_error_then_succeeds(self) -> None:
        error = urllib.error.HTTPError("https://example.org", 429, "Too Many Requests", {}, None)
        call = Mock(side_effect=[error, {"ok": True}])

        with patch("bioagent.integrations.http_client.time.sleep") as sleep:
            result = request_json(call, host="api.example.org", min_interval=0.0)

        self.assertEqual(result, {"ok": True})
        self.assertEqual(call.call_count, 2)
        sleep.assert_called_once_with(1.0)

    def test_request_json_honors_integer_retry_after_header(self) -> None:
        error = urllib.error.HTTPError("https://example.org", 429, "Too Many Requests", {"Retry-After": "2"}, None)
        call = Mock(side_effect=[error, {"ok": True}])

        with patch("bioagent.integrations.http_client.time.sleep") as sleep:
            result = request_json(call, host="api.example.org", min_interval=0.0)

        self.assertEqual(result, {"ok": True})
        sleep.assert_called_once_with(2)

    def test_request_json_returns_none_after_retryable_http_exhausted(self) -> None:
        error = urllib.error.HTTPError("https://example.org", 503, "Unavailable", {}, None)
        call = Mock(side_effect=[error, error, error])

        with patch("bioagent.integrations.http_client.time.sleep"):
            result = request_json(call, host="api.example.org", min_interval=0.0)

        self.assertIsNone(result)
        self.assertEqual(call.call_count, 3)

    def test_rate_limiter_sleeps_for_second_call_within_interval(self) -> None:
        limiter = RateLimiter()

        with patch("bioagent.integrations.http_client.time.monotonic", return_value=100.0), patch(
            "bioagent.integrations.http_client.time.sleep"
        ) as sleep:
            limiter.acquire(0.35)
            limiter.acquire(0.35)

        sleep.assert_called_once()
        self.assertAlmostEqual(sleep.call_args.args[0], 0.35)

    def test_is_placeholder_email_identifies_missing_and_placeholder_contacts(self) -> None:
        for value in (None, "", "you@example.com", "a@example.org", "x@localhost"):
            with self.subTest(value=value):
                self.assertTrue(is_placeholder_email(value))

        self.assertFalse(is_placeholder_email("real.user@uni.edu"))


if __name__ == "__main__":
    unittest.main()
