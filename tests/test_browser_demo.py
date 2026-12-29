import tempfile, unittest
from pathlib import Path
from orderpulse.browser_demo import BrowserDemo

class BrowserDemoTests(unittest.TestCase):
    def test_demo(self):
        with tempfile.TemporaryDirectory() as td:
            d=BrowserDemo(Path(td)/"demo.sqlite")
            self.assertEqual(d.dispatch("/api/dashboard")["orders"],40)
            d.dispatch("/api/pause",{"paused":True})
            d.dispatch("/api/demo",{"action":"seed"})
            self.assertEqual(d.tick(),0)
            self.assertEqual(d.dispatch("/api/dashboard")["counts"]["pending"],80)
            d.dispatch("/api/pause",{"paused":False}); d.tick()
            self.assertEqual(d.dispatch("/api/dashboard")["orders"],80)
            for a in ("duplicate","invalid"):d.dispatch("/api/demo",{"action":a});d.tick()
            before=d.dispatch("/api/dashboard")
            self.assertEqual(before["counts"]["duplicate"],1)
            self.assertEqual(before["counts"]["quarantined"],1)
            row=next(e for e in before["recent"] if e["outcome"]=="quarantined")
            event=row["event"];event["schema_version"]=1
            d.dispatch("/api/repair",{"source_id":row["id"],"event":event});d.tick()
            self.assertEqual(d.dispatch("/api/dashboard")["counts"]["duplicate"],2)
            d.dispatch("/api/replay")
            after=d.dispatch("/api/dashboard")
            self.assertEqual(after["orders"],80)
            self.assertEqual(after["fulfilled_minor"],before["fulfilled_minor"])
