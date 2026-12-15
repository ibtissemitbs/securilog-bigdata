import unittest
from unittest.mock import patch
import probe


class Checks(unittest.TestCase):
    def test_health(self):
        with patch.object(probe, "read", return_value={"status":"ok"}):
            self.assertIn('securilog_available{service="webapp"} 1', probe.probe("webapp"))

    def test_alerts(self):
        with patch.object(probe, "read", return_value=dict(nombre_alertes=2, minutes=5, analyse_limitee=False)):
            self.assertIn("securilog_alerts 2", probe.probe("alertes"))

    def test_empty(self):
        with patch.object(probe, "read", return_value=dict(count=0,_shards=dict(total=1,failed=0))):
            self.assertIn("securilog_events_5m 0", probe.probe("elasticsearch"))

    def test_failure(self):
        with patch.object(probe, "read", side_effect=TimeoutError):
            rows = probe.probe("elasticsearch")
            self.assertEqual(len(rows),2)
            self.assertTrue(rows[0].endswith(" 0"))
