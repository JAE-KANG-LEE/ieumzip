import unittest
from unittest.mock import patch
from backend import providers, settings

class DaejeonSearch(unittest.TestCase):
    def test_contract_region_codes(self):
        expected = {"대전 동구":"30110", "대전 중구":"30140", "대전 서구":"30170", "대전 유성구":"30200", "대전 대덕구":"30230"}
        self.assertEqual(settings.REGIONS, expected)
        with patch.object(providers, "MODE", "live"), patch.object(providers, "public_rows", return_value=([], 0)) as fetch:
            for region, code in expected.items():
                providers.contracts(region, "202501")
                self.assertEqual(fetch.call_args.args[1]["LAWD_CD"], code)

    def test_outside_region(self):
        for mode in ("demo", "live"):
            with patch.object(providers, "MODE", mode), self.assertRaises(providers.ToolError) as ctx:
                providers.contracts("서울 중구", "202501")
            self.assertEqual(ctx.exception.code, "BAD_REGION")
