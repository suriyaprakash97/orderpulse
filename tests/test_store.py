from copy import deepcopy
import sqlite3
import tempfile
import unittest
from pathlib import Path
from orderpulse.contracts import new_event
from orderpulse.store import EventStore
from orderpulse.demo import scenario

def order(tenant="tenant-A", entity="order-1", seq=1, status="fulfilled", qty=2):
    return new_event(tenant, "order.snapshot", entity, seq, {"store_id":"store-1",
        "status":status,"currency":"INR","amount_minor":qty*12500,
        "items":[{"sku":"tea","quantity":qty,"unit_price_minor":12500}]})

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name)/"demo.sqlite"
        self.s = EventStore(self.db)
    def tearDown(self):
        self.tmp.cleanup()

    def test_at_least_once_and_sequence(self):
        earlier = order(seq=1,status="created")
        latest = order(seq=2)
        identical_version = deepcopy(latest)
        identical_version["event_id"] = "another-id"
        self.s.submit([latest, earlier, latest, identical_version])
        self.s.process_batch()
        d = self.s.dashboard()
        self.assertEqual(d["counts"], {"accepted":2,"duplicate":2,"quarantined":0,"pending":0})
        self.assertEqual(d["orders"],1)
        self.assertEqual(d["fulfilled_minor"],25000)

    def test_contract_collision_and_repair(self):
        original = order()
        event_id_collision = deepcopy(original)
        event_id_collision["payload"]["status"] = "cancelled"
        sequence_collision = order(status="cancelled")
        invalid = order(entity="other")
        invalid["schema_version"] = 2
        ids=self.s.submit([original,event_id_collision,sequence_collision,invalid,{"bad":"event"}])
        self.s.process_batch()
        d = self.s.dashboard()
        self.assertEqual(d["counts"]["quarantined"],4)
        fixed = deepcopy(invalid)
        fixed["schema_version"]=1
        self.s.submit([fixed],repaired_from=ids[3])
        self.s.process_batch()
        d=self.s.dashboard()
        self.assertEqual(d["orders"],2)
        self.assertEqual(d["counts"]["quarantined"],4)
        self.assertEqual(d["recent"][0]["repaired_from"],ids[3])

    def test_paused_restart_recovery(self):
        self.s.pause(True)
        self.s.submit([order()])
        self.assertEqual(self.s.process_batch(),0)
        self.assertEqual(self.s.dashboard()["counts"]["pending"],1)
        reopened=EventStore(self.db)
        self.assertTrue(reopened.dashboard()["paused"])
        reopened.pause(False)
        self.assertEqual(reopened.process_batch(),1)
        self.assertEqual(reopened.dashboard()["fulfilled_minor"],25000)

    def test_transaction_rollback_if_projection_fails(self):
        self.s.submit([order()])
        with self.s.connection() as c:
            c.execute("CREATE TRIGGER fail_projection BEFORE INSERT ON orders BEGIN SELECT RAISE(ABORT,'fault'); END;")
        with self.assertRaises(sqlite3.IntegrityError):
            self.s.process_batch()
        self.assertEqual(self.s.dashboard()["counts"]["pending"],1)
        with self.s.connection() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM journal").fetchone()[0],0)
            c.execute("DROP TRIGGER fail_projection")
        self.s.process_batch()
        self.assertEqual(self.s.dashboard()["orders"],1)

    def test_replay_equal_after_projection_loss_and_tenant_isolation(self):
        self.s.submit([order("tenant-A"),order("tenant-B"),order("tenant-A",seq=2,status="cancelled")])
        self.s.process_batch()
        before=self.s.dashboard()
        with self.s.transaction() as c:
            c.execute("DELETE FROM orders")
        self.assertEqual(self.s.dashboard()["orders"],0)
        self.assertEqual(self.s.replay()["replayed"],3)
        after=self.s.dashboard()
        for key in ("orders","counts","fulfilled_minor","stores","inventory"):
            self.assertEqual(before[key],after[key])
        self.assertEqual(after["orders"],2)
        self.assertEqual(after["fulfilled_minor"],25000)
        self.assertEqual(after["replay_count"],1)

    def test_inventory_reserved(self):
        snapshot = new_event("tenant-A","inventory.snapshot","store-1.tea",1,
                             {"store_id":"store-1","sku":"tea","on_hand":10})
        self.s.submit([snapshot,order(status="created")])
        self.s.process_batch()
        self.assertEqual(self.s.dashboard()["inventory"][0]["available"],8)
        self.s.submit([order(seq=2,status="fulfilled")])
        self.s.process_batch()
        self.assertEqual(self.s.dashboard()["inventory"][0]["available"],10)

    def test_scenario_and_validation(self):
        events=scenario(40)
        self.s.submit(events)
        self.s.process_batch(500)
        before=self.s.dashboard()
        self.assertEqual(before["orders"],40)
        self.assertEqual(before["counts"]["accepted"],96)
        self.assertEqual(len(before["inventory"]),16)
        self.assertEqual(before["counts"]["quarantined"],0)
        self.s.replay()
        self.assertEqual(self.s.dashboard()["fulfilled_minor"],before["fulfilled_minor"])

    def test_malformed_inputs(self):
        invalid=order();invalid["payload"]["amount_minor"]=1
        self.s.submit([invalid,None,[], "hello"])
        self.s.process_batch()
        self.assertEqual(self.s.dashboard()["counts"]["quarantined"],4)
        self.assertEqual(self.s.dashboard()["orders"],0)
        with self.assertRaises(ValueError):
            self.s.submit([float("nan")])

if __name__ == "__main__":
    unittest.main()
