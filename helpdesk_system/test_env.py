import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase

from .env import env_bool, env_list, load_dotenv, parse_dotenv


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

    def test_env_bool_and_env_list_helpers(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TEST_BOOL_FLAG", None)
            os.environ.pop("TEST_LIST_VAL", None)
            self.assertTrue(env_bool("TEST_BOOL_FLAG", default=True))
            self.assertFalse(env_bool("TEST_BOOL_FLAG", default=False))
            self.assertEqual(env_list("TEST_LIST_VAL"), [])

        with patch.dict(os.environ, {
            "TEST_BOOL_FLAG": "false",
            "TEST_LIST_VAL": " helpdesk-n2.cv , www.helpdesk-n2.cv , ",
        }):
            self.assertFalse(env_bool("TEST_BOOL_FLAG", default=True))
            self.assertEqual(env_list("TEST_LIST_VAL"), ["helpdesk-n2.cv", "www.helpdesk-n2.cv"])

        with patch.dict(os.environ, {"TEST_BOOL_FLAG": "True"}):
            self.assertTrue(env_bool("TEST_BOOL_FLAG", default=False))
