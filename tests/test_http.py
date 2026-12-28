from pathlib import Path
import json
import tempfile
import threading
import unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from orderpulse.server import make_server
from orderpulse.store import EventStore

class HTTPTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=EventStore(Path(self.tmp.name)/"http.sqlite")
        self.server=make_server(self.store,0)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.base=f"http://127.0.0.1:{self.server.server_port}"
    def tearDown(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.tmp.cleanup()
    def api(self,path,body=None):
        request=Request(self.base+path, data=None if body is None else json.dumps(body).encode(),
                        headers={"Content-Type":"application/json"})
        with urlopen(request,timeout=3) as r:
            return r.status,json.load(r)
    def test_demo_flow(self):
        self.assertEqual(self.api("/health")[1]["mode"],"local")
        with urlopen(self.base,timeout=3) as resp:
            self.assertIn(b"OrderPulse",resp.read())
            self.assertIn("default-src",resp.headers["Content-Security-Policy"])
        self.api("/api/pause",{"paused":True})
        self.assertEqual(self.api("/api/demo",{"action":"seed","count":2})[0],202)
        self.assertEqual(self.store.process_batch(),0)
        self.api("/api/pause",{"paused":False})
        self.store.process_batch()
        self.assertEqual(self.api("/api/dashboard")[1]["orders"],2)
        self.api("/api/demo",{"action":"duplicate"});self.api("/api/demo",{"action":"invalid"})
        self.store.process_batch()
        counts=self.api("/api/dashboard")[1]["counts"]
        self.assertEqual(counts["duplicate"],1)
        self.assertEqual(counts["quarantined"],1)
        self.api("/api/replay",{})
        self.assertEqual(self.api("/api/dashboard")[1]["orders"],2)
    def test_reject_cross_origin(self):
        req=Request(self.base+"/api/pause",data=b'{"paused": true}',
                    headers={"Content-Type":"application/json","Origin":"https://example.com"})
        with self.assertRaises(HTTPError) as err:
            urlopen(req,timeout=3)
        self.assertEqual(err.exception.code,403)

if __name__ == "__main__":
    unittest.main()
