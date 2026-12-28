"use strict";
const $ = id => document.getElementById(id);
const integer = new Intl.NumberFormat("en-IN");
const rupees = new Intl.NumberFormat("en-IN", {style:"currency", currency:"INR", maximumFractionDigits:0});
let current = null, selectedEvent = null, busy = false, lastRefresh = 0;
function node(tag, cls, value) { const el=document.createElement(tag); if(cls) el.className=cls; if(value!==undefined) el.textContent=String(value ?? "—"); return el; }
function set(id,value){ $(id).textContent=String(value); }
async function call(path,body){const resp=await fetch(path,body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}); const json=await resp.json(); if(!resp.ok) throw new Error(json.error||"Request failed"); return json;}
function cell(tr,text,cls){const td=node("td",cls,text);tr.append(td);return td;}
function describe(main,sub){const wrapper=node("div");wrapper.append(node("span","cell-main",main),node("span","cell-secondary",sub));return wrapper;}
function render(data) {
 current=data; const c=data.counts;
 set("latency",integer.format(data.p95_latency_ms)+" ms"); set("replays",data.replay_count);
 $("state").className="state"+(data.paused?" paused":""); $("state").replaceChildren(node("span","dot"),document.createTextNode(data.paused?"Worker paused":c.pending?"Processing backlog":"Operational"));
 set("queue-flow",c.pending+" pending");set("journal-flow",c.accepted+" accepted");set("quarantine-flow","Quarantine ("+c.quarantined+")");
 set("sales",rupees.format(data.fulfilled_minor/100));set("orders",integer.format(data.orders));set("open-orders",data.open_orders+" open orders");
 set("accepted",integer.format(c.accepted));set("duplicates",integer.format(c.duplicate));set("quarantined",integer.format(c.quarantined));
 set("pause-btn",data.paused?"Resume worker":"Pause worker");
 const filter=$("tenant"), prior=filter.value, tenants=[...new Set(data.stores.map(s=>s.tenant))].sort();
 filter.replaceChildren(new Option("All tenants",""),...tenants.map(t=>new Option(t,t)));if(tenants.includes(prior))filter.value=prior;
 renderBusiness(); const tbody=$("events");tbody.replaceChildren();
 for(const e of data.recent){const tr=node("tr");cell(tr,"#"+e.id);const outcome=cell(tr,"");outcome.append(node("span","pill "+e.outcome,e.outcome));cell(tr,e.tenant_id);const entity=cell(tr,"");entity.append(describe(e.entity_id??"—",e.sequence===undefined?"—":"seq "+e.sequence));cell(tr,e.detail||"Awaiting worker");const button=node("button","inspect","View");button.addEventListener("click",()=>inspect(e));cell(tr,"").append(button);tbody.append(tr);}
 if(!data.recent.length){const tr=node("tr"),td=cell(tr,"No events yet.","empty");td.colSpan=6;tbody.append(tr);}
 set("clock","Updated "+new Date().toLocaleTimeString());
}
function renderBusiness(){
 if(!current)return;
 const tenant=$("tenant").value;
 const stores=current.stores.filter(s=>!tenant||s.tenant===tenant).sort((a,b)=>b.fulfilled_minor-a.fulfilled_minor);
 const list=$("stores");list.replaceChildren(); const highest=Math.max(1,...stores.map(s=>s.fulfilled_minor));
 for(const s of stores){const item=node("div","store"),summary=node("div","summary");
 summary.append(describe(s.store,s.tenant+" · "+s.orders+" orders · "+s.open_orders+" open"),node("strong","",rupees.format(s.fulfilled_minor/100))); const progress=node("progress");progress.max=highest;progress.value=s.fulfilled_minor;progress.setAttribute("aria-label",s.tenant+" "+s.store+" fulfilled sales");item.append(summary,progress);list.append(item);}
 if(!stores.length) list.append(node("p","empty","Generate some orders first."));
 const inv=$("inventory");inv.replaceChildren();
 const rows=current.inventory.filter(s=>!tenant||s.tenant===tenant).sort((a,b)=>a.available-b.available).slice(0,8);
 for(const row of rows){const tr=node("tr");cell(tr,"").append(describe(row.sku,row.tenant+" / "+row.store));cell(tr,row.on_hand);cell(tr,row.reserved);cell(tr,row.available,row.available<0?"negative":"");inv.append(tr);}
 if(!rows.length){const tr=node("tr"),td=cell(tr,"No stock snapshots yet.","empty");td.colSpan=4;inv.append(tr);}
}
function inspect(event){selectedEvent=event;set("dialog-title","Inbox row #"+event.id+" · "+event.outcome);set("dialog-reason",event.detail);$("payload").value=JSON.stringify(event.event,null,2);$("payload").readOnly=event.outcome!=="quarantined";$("repair").hidden=event.outcome!=="quarantined";$("repair-note").hidden=event.outcome!=="quarantined";$("event-dialog").showModal();}
async function refresh(){const token=++lastRefresh;try{const data=await call("/api/dashboard");if(token===lastRefresh)render(data);}catch(err){if(token===lastRefresh)set("clock","Service unavailable");}}
function feedback(msg,error=false){set("feedback",msg);$("feedback").classList.toggle("error",error);}
async function action(name){
 if(busy)return;busy=true; for(const b of document.querySelectorAll("[data-action]"))b.disabled=true;
 try{let msg;
 if(name==="pause"){const r=await call("/api/pause",{paused:!current?.paused});msg=r.paused?"Worker paused. New events remain durably queued.":"Worker resumed. Pending events will drain.";}
 else if(name==="replay"){const r=await call("/api/replay",{});msg="Rebuilt projections from "+r.replayed+" accepted events in "+r.elapsed_ms+" ms.";}
 else {const r=await call("/api/demo",{action:name,count:40});msg="Queued "+r.queued+" event(s). Observe outcomes in the event trace.";}
 feedback(msg);await refresh();
 }catch(err){feedback(err.message,true);}finally{busy=false;for(const b of document.querySelectorAll("[data-action]"))b.disabled=false;}
}
document.querySelectorAll("[data-action]").forEach(b=>b.addEventListener("click",()=>action(b.dataset.action)));
$("tenant").addEventListener("change",renderBusiness);
$("repair").addEventListener("click",async()=>{if(!selectedEvent)return;try{const event=JSON.parse($("payload").value);const r=await call("/api/repair",{source_id:selectedEvent.id,event});$("event-dialog").close();feedback("Correction queued as row #"+r.queued[0]+". The original remains quarantined.");await refresh();}catch(err){set("dialog-reason",err.message);}});
refresh();setInterval(refresh,1000);
