"use strict";
const worker=new Worker("worker.js"), pending=new Map();
let sequence=0,failed=false;
worker.onmessage=({data})=>{
  const item=pending.get(data.id);if(!item)return;
  clearTimeout(item.timer);pending.delete(data.id);
  if(data.error)item.reject(new Error(data.error));else item.resolve(data.result);
};
worker.onerror=()=>{
  failed=true;
  for(const item of pending.values()){clearTimeout(item.timer);item.reject(new Error("Python runtime unavailable"))}
  pending.clear();
};
window.orderPulseCall=(path,body)=>new Promise((resolve,reject)=>{
  if(failed)return reject(new Error("Python runtime unavailable. Reload to retry."));
  const id=++sequence;const timer=setTimeout(()=>{pending.delete(id);reject(new Error("Python runtime timed out. Reload to retry."))},90000);
  pending.set(id,{resolve,reject,timer});worker.postMessage({id,path,body});
});
