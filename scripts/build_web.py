"""Assemble a GitHub Pages artifact from the shared Python and dashboard source."""
from pathlib import Path
import shutil, zipfile
root=Path(__file__).resolve().parents[1]
out=root/"dist"/"site"
if out.exists():
    shutil.rmtree(out)
out.mkdir(parents=True)
for name in ("app.js","style.css","index.html"):
    shutil.copy(root/"orderpulse"/"static"/name,out/name)
for name in ("worker.js","transport.js","staticwebapp.config.json"):
    shutil.copy(root/"web_demo"/name,out/name)
p=out/"index.html"
s=p.read_text().replace('href="/style.css"','href="./style.css"').replace('src="/app.js"','src="./transport.js" defer></script><script src="./app.js"')
s=s.replace("LOCAL MODE · ₹0 CLOUD","BROWSER MODE · FREE HOSTING").replace("REAL LOCAL PROCESSING","REAL PYTHON / SQLITE IN BROWSER").replace("Durable inbox","Session inbox").replace("Local architecture lab","Public browser architecture lab").replace("SQLite WAL · versioned snapshots · rebuildable read models · no Azure credentials · no external services","Python (WebAssembly) · session-only SQLite · synthetic data · no paid backend services. Reload resets the lab.").replace("Ready. Generate a scenario to begin.","Starting the Python runtime. Initial download can take a moment.").replace("Connecting…","Loading Python…")
s=s.replace('<span id="clock"','<a class="tag" href="https://github.com/" id="source-link" hidden>Source</a><span id="clock"') if False else s
p.write_text(s)
p=out/"app.js"
s=p.read_text().replace('async function call(path,body){','async function call(path,body){if(window.orderPulseCall)return window.orderPulseCall(path,body);')
s=s.replace("New events remain durably queued.","New events remain queued in this browser session.")
s=s.replace('if(token===lastRefresh)render(data);','if(token===lastRefresh){render(data);if(!window.demoReady){window.demoReady=true;feedback("Python runtime ready. Try the failure and recovery controls.");}}')
# Initial load may take longer than refresh interval; do not stack requests.
s=s.replace('refresh();setInterval(refresh,1000);','(async()=>{while(!window.demoReady){await refresh();if(!window.demoReady)await new Promise(r=>setTimeout(r,1500));}setInterval(refresh,1000);})();')
p.write_text(s)
with zipfile.ZipFile(out/"orderpulse.zip","w",zipfile.ZIP_DEFLATED) as z:
    for name in ("__init__.py","contracts.py","demo.py","store.py","browser_demo.py"):
        z.write(root/"orderpulse"/name,"orderpulse/"+name)
(out/".nojekyll").touch()
print(out)
