import unittest
from unittest.mock import patch
from backend import advanced, settings
from backend.tools import Registry

class AdvancedTests(unittest.TestCase):
    def test_catalog_and_codes(self):
        codes = list(settings.REGIONS.values())
        self.assertEqual(len(set(codes)), 5)
        self.assertTrue(all(len(c)==5 and c.isdigit() for c in codes))

    def test_anomaly_rules(self):
        request={"name":"places","event":"tool_request","detail":{"query":"역"}}
        events=[{"name":"도구 계획","event":"decision","detail":{"order":["contracts"]}},request,request]
        self.assertEqual(len(advanced.inspect_run(events)),2)

    def test_calendar_uses_stored_values(self):
        with patch.object(advanced.storage,"read",return_value=[{"title":"답사","start":"2027-01-01T10:00:00","end":"2027-01-01T11:00:00"}]),patch.object(advanced,"calendar_request",return_value={"id":"ok"}) as send:
            result=Registry(lambda *args:None).call("calendar_save",plan_id="a"*36)
            self.assertTrue(result["ok"])
            self.assertEqual(send.call_args.kwargs["json"]["summary"],"답사")
