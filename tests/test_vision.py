import unittest
from types import SimpleNamespace

from ancestory.services.vision import _analyze


class VisionTest(unittest.IsolatedAsyncioTestCase):
    async def test_transcription_disables_reasoning(self):
        calls = []

        async def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(
                message=SimpleNamespace(content="Births Registered 1910"), finish_reason="stop")])

        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        text = await _analyze(client, "gpt://f/qwen", "Прочитай", [("Страница 1", "data:image/jpeg;base64,AA")])
        self.assertEqual("Births Registered 1910", text)
        self.assertEqual("none", calls[0]["reasoning_effort"])


if __name__ == "__main__":
    unittest.main()
