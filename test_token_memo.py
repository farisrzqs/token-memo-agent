"""Offline tests: python3 -m unittest test_token_memo -v"""
import base64
import os
import tempfile
import unittest
from unittest import mock

import token_memo as tm


class TestMintParsing(unittest.TestCase):
    def _mint_bytes(self, mint_auth=None, freeze_auth=None):
        raw = bytearray(82)
        if mint_auth:
            raw[0:4] = (1).to_bytes(4, "little")
            raw[4:36] = mint_auth
        raw[36:44] = (1_000_000).to_bytes(8, "little")
        raw[44] = 6
        raw[45] = 1
        if freeze_auth:
            raw[46:50] = (1).to_bytes(4, "little")
            raw[50:82] = freeze_auth
        return base64.b64encode(bytes(raw)).decode()

    def test_revoked_authorities(self):
        parsed = tm.parse_mint_account(self._mint_bytes())
        self.assertIsNone(parsed["mint_authority"])
        self.assertIsNone(parsed["freeze_authority"])
        self.assertEqual(parsed["supply_raw"], 1_000_000)
        self.assertEqual(parsed["decimals"], 6)

    def test_live_authority_decodes_to_base58(self):
        parsed = tm.parse_mint_account(self._mint_bytes(mint_auth=b"\x01" * 32))
        self.assertTrue(parsed["mint_authority"])
        self.assertNotIn("0", parsed["mint_authority"])  # base58 alphabet

    def test_short_account_rejected(self):
        with self.assertRaises(ValueError):
            tm.parse_mint_account(base64.b64encode(b"\x00" * 10).decode())


class TestAnalysis(unittest.TestCase):
    def test_sample_flags(self):
        data = dict(tm.SAMPLE)
        result = tm.analyse(data)
        joined = " ".join(result["flags"])
        self.assertIn("Low float", joined)
        self.assertIn("Freeze authority", joined)
        self.assertAlmostEqual(result["top1_share"], 0.30)
        self.assertAlmostEqual(result["supply_gap"], 0.0)

    def test_missing_data_is_labelled_not_invented(self):
        memo = tm.build_memo({"coin": {"name": "X", "symbol": "x",
                                       "market_data": {}},
                              "sources": [], "errors": []})
        self.assertIn("not returned", memo)

    def test_sub_dollar_price_keeps_precision(self):
        self.assertEqual(tm.fmt(0.199766, money=True), "$0.199766")
        self.assertEqual(tm.fmt(663_247_507, money=True), "$663,247,507")

    def test_sparkline_shape(self):
        line = tm.sparkline([1, 2, 3, 2, 1])
        self.assertEqual(len(line), 5)


class TestPartialOnchain(unittest.TestCase):
    def test_largest_accounts_429_keeps_supply_and_authorities(self):
        mint_raw = bytearray(82)
        mint_raw[36:44] = (5_000_000).to_bytes(8, "little")
        mint_raw[44] = 6

        def fake_rpc(method, params):
            if method == "getTokenSupply":
                return {"value": {"uiAmountString": "5", "decimals": 6}}
            if method == "getAccountInfo":
                return {"value": {"data": [
                    base64.b64encode(bytes(mint_raw)).decode(), "base64"]}}
            raise RuntimeError("HTTP Error 429: Too Many Requests")

        with mock.patch.object(tm, "rpc", fake_rpc), \
                mock.patch.object(tm.time, "sleep", lambda *_: None):
            snap = tm.onchain_snapshot("SomeMint111")
        self.assertEqual(snap["supply_ui"], "5")
        self.assertTrue(snap["authorities_known"])
        self.assertEqual(snap["largest"], [])
        self.assertEqual(len(snap["errors"]), 1)
        memo = tm.build_memo({"coin": {}, "onchain": snap,
                              "sources": [], "errors": snap["errors"]})
        self.assertIn("none (revoked)", memo)       # parsed: really revoked
        self.assertIn("getTokenLargestAccounts", memo)  # failure is shown

    def test_unknown_authority_is_not_claimed_revoked(self):
        snap = {"mint": "M", "supply_ui": "5", "authorities_known": False,
                "mint_authority": None, "freeze_authority": None,
                "largest": []}
        memo = tm.build_memo({"coin": {}, "onchain": snap,
                              "sources": [], "errors": []})
        self.assertNotIn("revoked", memo)
        self.assertIn("| Mint authority | not returned |", memo)


class TestEnvAndHtml(unittest.TestCase):
    def test_dotenv_loader_never_overrides_environment(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".env", delete=False) as fh:
            fh.write("# comment\nTM_TEST_A=from-file\nTM_TEST_B='quoted'\n")
            path = fh.name
        try:
            with mock.patch.dict(os.environ, {"TM_TEST_A": "from-shell"}):
                tm.load_dotenv(path)
                self.assertEqual(os.environ["TM_TEST_A"], "from-shell")
                self.assertEqual(os.environ["TM_TEST_B"], "quoted")
        finally:
            os.unlink(path)
            os.environ.pop("TM_TEST_B", None)

    def test_pro_plan_uses_pro_host_and_header(self):
        seen = {}

        def fake_fetch(url, headers=None, payload=None):
            seen["url"], seen["headers"] = url, headers
            return {}

        env = {"COINGECKO_API_KEY": "test-key",
               "COINGECKO_API_PLAN": "pro"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(tm, "fetch_json", fake_fetch):
            tm.cg_get("/ping")
        self.assertTrue(seen["url"].startswith(
            "https://pro-api.coingecko.com/api/v3"))
        self.assertEqual(seen["headers"].get("x-cg-pro-api-key"), "test-key")

    def test_html_renders_tables_not_pre(self):
        data = dict(tm.SAMPLE)
        data.update(sources=["fixture"], errors=[],
                    category="Sample Category")
        page = tm.build_html(data)
        self.assertIn("<table>", page)
        self.assertIn("Sample Token", page)
        self.assertIn("coingecko.com", page)
        self.assertNotIn("<pre>", page)


if __name__ == "__main__":
    unittest.main()
