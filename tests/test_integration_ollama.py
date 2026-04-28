from __future__ import annotations

import json
import unittest
import urllib.error
import urllib.request


class OllamaIntegrationTests(unittest.TestCase):
    def test_ollama_tags_endpoint_responds_when_running(self) -> None:
        url = "http://127.0.0.1:11434/api/tags"
        request = urllib.request.Request(url)
        try:
            with urllib.request.urlopen(request, timeout=2) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            self.skipTest("Ollama not reachable on 127.0.0.1:11434")
            return
        self.assertIn("models", payload)


if __name__ == "__main__":
    unittest.main()

