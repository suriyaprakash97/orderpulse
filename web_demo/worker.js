/* Pinned Python runtime; all customer-free synthetic events are processed locally. */
"use strict";
const root="https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
let py, demo, timer;
const ready=(async()=>{
  importScripts(root+"pyodide.js");
  py=await loadPyodide({indexURL:root});
  await py.loadPackage("sqlite3");
  const response=await fetch("orderpulse.zip");
  if(!response.ok)throw Error("Python bundle unavailable");
  py.unpackArchive(await response.arrayBuffer(),"zip",{extractDir:"/home/pyodide"});
  py.runPython("import sys; sys.path.insert(0, '/home/pyodide')\nfrom orderpulse.browser_demo import BrowserDemo\nimport json\ndemo=BrowserDemo()");
  demo=py.globals.get("demo");
  timer=setInterval(()=>{try{demo.tick()}catch(err){console.error("Local worker error",err.message)}},250);
})();
self.onmessage=async({data})=>{
  const {id,path,body}=data;
  try{
    await ready;
    py.globals.set("_path",path);py.globals.set("_body_json",JSON.stringify(body??null));
    const result=py.runPython("json.dumps(demo.dispatch(_path,json.loads(_body_json)),ensure_ascii=True)");
    self.postMessage({id,result:JSON.parse(result)});
  }catch(err){self.postMessage({id,error:String(err.message||err).split("\n").filter(Boolean).slice(-1)[0]});}
};
