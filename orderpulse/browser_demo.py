"""Session-local bridge for Pyodide. No network or public Python HTTP server."""
from .store import EventStore
from .demo import scenario, duplicate, invalid

class BrowserDemo:
    def __init__(self, path="/tmp/orderpulse.sqlite"):
        self.store = EventStore(path)
        self.store.submit(scenario())
        self.store.process_batch()
    def tick(self):
        return self.store.process_batch(limit=100)
    def dispatch(self, path, body=None):
        body = body or {}
        if path == "/api/dashboard":
            return self.store.dashboard()
        if path == "/api/pause":
            if type(body.get("paused")) is not bool:
                raise ValueError("paused must be true or false")
            self.store.pause(body["paused"])
            return {"paused":body["paused"]}
        if path == "/api/replay":
            return self.store.replay()
        if sum(self.store.dashboard()["counts"].values()) >= 4000:
            raise ValueError("Demo session limit reached. Refresh to start a clean lab.")
        if path == "/api/demo":
            action=body.get("action")
            if action == "seed":
                events=scenario(40)
                if self.store.dashboard()["inventory"]:
                    events=[e for e in events if e["event_type"]!="inventory.snapshot"]
            elif action in ("duplicate","invalid"):
                last=self.store.recent_accepted()
                if last is None:
                    raise ValueError("Generate and process events first")
                events=[duplicate(last) if action=="duplicate" else invalid(last)]
            else:
                raise ValueError("Unknown demo action")
            return {"queued":len(self.store.submit(events))}
        if path == "/api/repair":
            return {"queued":self.store.submit([body["event"]],repaired_from=body["source_id"])}
        raise ValueError("Unsupported demo action")
