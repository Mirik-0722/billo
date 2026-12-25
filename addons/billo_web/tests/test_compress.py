import gzip
import re

from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestCompress(HttpCase):
    def _sign_in(self):
        new_test_user(self.env, login="billo_gzip_user", password="Billo-gzip-user-1", groups="base.group_user")
        self.authenticate("billo_gzip_user", "Billo-gzip-user-1")

    def _get(self, path, encoding="gzip"):
        # stream=True + raw: the bytes as they travel, not what "requests" unpacks
        response = self.opener.get(self.base_url() + path, headers={"Accept-Encoding": encoding}, stream=True)
        return response, response.raw.read(decode_content=False)

    def test_page_is_compressed_for_a_browser_that_accepts_it(self):
        response, raw = self._get("/web/login")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("Content-Encoding"), "gzip")
        self.assertEqual(int(response.headers["Content-Length"]), len(raw))
        self.assertIn("Accept-Encoding", response.headers.get("Vary", ""))
        self.assertIn(b"<html", gzip.decompress(raw))

    def test_plain_answer_for_a_client_without_gzip(self):
        response, raw = self._get("/web/login", encoding="identity")
        self.assertFalse(response.headers.get("Content-Encoding"))
        self.assertIn(b"<html", raw)

    def test_script_bundle_is_compressed_and_the_same_twice(self):
        _, raw = self._get("/web/login")
        page = gzip.decompress(raw).decode()
        bundle = re.search(r'/web/assets/[^"]+\.min\.js', page).group(0)
        plain_response, plain = self._get(bundle, encoding="identity")
        self.assertFalse(plain_response.headers.get("Content-Encoding"))
        first_response, first = self._get(bundle)
        second_response, second = self._get(bundle)  # from the kept copy
        for response, raw in ((first_response, first), (second_response, second)):
            self.assertEqual(response.headers.get("Content-Encoding"), "gzip")
            self.assertIn("immutable", response.headers.get("Cache-Control", ""))
            self.assertEqual(gzip.decompress(raw), plain)
        self.assertLess(len(first), len(plain) / 2)

    def test_json_answer_is_compressed(self):
        self._sign_in()
        response = self.opener.post(
            self.base_url() + "/web/dataset/call_kw/ir.module.module/search_read",
            json={"jsonrpc": "2.0", "method": "call", "params": {
                "model": "ir.module.module", "method": "search_read", "args": [[]],
                "kwargs": {"fields": ["name", "shortdesc", "state"], "limit": 200}}},
            headers={"Accept-Encoding": "gzip"}, stream=True)
        raw = response.raw.read(decode_content=False)
        self.assertEqual(response.headers.get("Content-Encoding"), "gzip")
        self.assertIn(b'"result"', gzip.decompress(raw))

    def test_small_answer_is_left_alone(self):
        self._sign_in()
        response = self.opener.post(
            self.base_url() + "/web/dataset/call_kw/res.users/search_count",
            json={"jsonrpc": "2.0", "method": "call", "params": {
                "model": "res.users", "method": "search_count", "args": [[]], "kwargs": {}}},
            headers={"Accept-Encoding": "gzip"})
        self.assertFalse(response.headers.get("Content-Encoding"))
        self.assertIn("result", response.json())
