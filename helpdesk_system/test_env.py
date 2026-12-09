import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase

from .env import load_dotenv, parse_dotenv


class DotEnvLoaderTests(SimpleTestCase):
    def test_parse_dotenv_handles_quotes_comments_bom_and_exports(self):
        raw = "\n".join([
            "# full line comment",
            "",
            "PLAIN=hello",
            "export EXPORTED=world",
            'DOUBLE_QUOTED="line1\\nline2 # keep hash"',
            "SINGLE_QUOTED='exact # value'",
            "UNQUOTED_HASH=pass#123",
            "INLINE_COMMENT=value123 # trailing comment",
            "WITH_EQUALS=a=b=c",
            "EMPTY=",
            "INVALID LINE WITHOUT EQUALS",
            "BAD KEY=nope",
        ])
        parsed = parse_dotenv(raw)
        self.assertEqual(parsed, {
            "PLAIN": "hello",
            "EXPORTED": "world",
            "DOUBLE_QUOTED": "line1\nline2 # keep hash",
            "SINGLE_QUOTED": "exact # value",
            "UNQUOTED_HASH": "pass#123",
            "INLINE_COMMENT": "value123",
            "WITH_EQUALS": "a=b=c",
            "EMPTY": "",
        })

    def test_load_dotenv_missing_file_is_noop(self):
        with TemporaryDirectory() as tmp:
            self.assertEqual(load_dotenv(Path(tmp) / ".env"), {})

    def test_load_dotenv_respects_existing_environ_and_utf8_bom(self):
        with TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_bytes(
                b"\xef\xbb\xbfDOTENV_TEST_NEW=from_file\nDOTENV_TEST_EXISTING=from_file\n"
            )
            with patch.dict(os.environ, {"DOTENV_TEST_EXISTING": "from_shell"}, clear=False):
                os.environ.pop("DOTENV_TEST_NEW", None)
                applied = load_dotenv(env_file)
                self.assertEqual(applied, {"DOTENV_TEST_NEW": "from_file"})
                self.assertEqual(os.environ["DOTENV_TEST_NEW"], "from_file")
                self.assertEqual(os.environ["DOTENV_TEST_EXISTING"], "from_shell")

                applied_override = load_dotenv(env_file, override=True)
                self.assertEqual(applied_override["DOTENV_TEST_EXISTING"], "from_file")
                self.assertEqual(os.environ["DOTENV_TEST_EXISTING"], "from_file")
