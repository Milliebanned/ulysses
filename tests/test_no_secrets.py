"""Ulysses holds no keys. This test fails if anything that looks like a
credential is committed to the repository."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PATTERNS = {
    "Google API key": re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    "Telegram bot token": re.compile(r"\b\d{8,10}:AA[0-9A-Za-z_\-]{30,}"),
    "Anthropic/OpenAI style key": re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"),
    "Pinecone key": re.compile(r"\bpcsk_[A-Za-z0-9_\-]{20,}"),
    "Apify token": re.compile(r"\bapify_api_[A-Za-z0-9]{20,}"),
    "Bearer token": re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{24,}"),
}
SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules"}


class NoSecretsTest(unittest.TestCase):
    def test_no_credentials_in_repo(self):
        hits = []
        for path in ROOT.rglob("*"):
            if not path.is_file() or SKIP_DIRS & set(path.parts):
                continue
            try:
                text = path.read_text(errors="ignore")
            except OSError:
                continue
            for label, pat in PATTERNS.items():
                if pat.search(text):
                    hits.append(f"{path.relative_to(ROOT)}: {label}")
        self.assertEqual(hits, [], "possible credentials committed:\n" + "\n".join(hits))


if __name__ == "__main__":
    unittest.main()
