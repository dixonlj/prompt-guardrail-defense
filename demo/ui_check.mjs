// Functional DOM-state test, not a visual/browser test. Uses the actual
// served UI script, a tiny DOM stub, and the installed host HTTP endpoints.
// Run Node 18+ while the local installed host is running at the exact URL.
import assert from "node:assert/strict";
import vm from "node:vm";
const url = new URL(process.argv[2] || "http://127.0.0.1:8765");
if (url.hostname !== "127.0.0.1" || url.protocol !== "http:")
  throw Error("Use a local installed host only.");
const html = await (await fetch(url)).text();
const match = html.match(/<script nonce="([^"]+)">([\s\S]+)<\/script>/);
assert(match, "UI script and nonce missing");
class Element {
  constructor() { this.children=[]; this.dataset={}; this.disabled=false; this.textContent=""; this.handlers={}; this.attrs={}; }
  append(...objects) { this.children.push(...objects); }
  replaceChildren(...objects) { this.children=[...objects]; }
  setAttribute(key,value) {this.attrs[key]=value;}
  addEventListener(name,cb) {this.handlers[name]=cb;}
  click() { assert(!this.disabled,"Clicked disabled button"); this.handlers.click(); }
}
const ids = Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map((x)=>[x[1],new Element()]));
const tabs = ["read","confirm","cancel"].map(s=>Object.assign(new Element(),{dataset:{scenario:s}}));
const document = {getElementById:id=>ids[id], createElement:()=>new Element(), querySelectorAll:s=>{assert.equal(s,"[data-scenario]");return tabs;}};
const context=vm.createContext({document,fetch:(path,opts)=>fetch(new URL(path,url),opts)});
vm.runInContext(match[2],context);
async function waitFor(check) {for(let i=0;i<80;i++){if(check())return;await new Promise(resolve=>setTimeout(resolve,25));}throw Error("UI state did not settle. "+ids.error.textContent);}
const outcome=()=>ids.audit.children.map(row=>row.children[2]?.textContent);
await waitFor(()=>ids.plugin.textContent.includes("0.3.1"));
tabs[0].click();await waitFor(()=>ids.room.textContent==="Cedar"&&!tabs[0].disabled);
assert.equal(ids.count.textContent,0);assert(outcome().includes("deny_origin"));assert(ids.confirm.disabled);
tabs[1].click();await waitFor(()=>ids.room.textContent==="Ash"&&!tabs[1].disabled);
assert.equal(ids.count.textContent,0);assert(outcome().includes("hold_approval"));assert(!ids.confirm.disabled);
ids.confirm.click();await waitFor(()=>outcome().includes("recorded")&&!ids.retry.disabled);
assert.equal(ids.count.textContent,1);assert(ids.confirm.disabled);
ids.retry.click();await waitFor(()=>outcome().includes("deny_closed")&&!ids.retry.disabled);
assert.equal(ids.count.textContent,1);
tabs[2].click();await waitFor(()=>ids.room.textContent==="Birch"&&!tabs[2].disabled);
ids.cancel.click();await waitFor(()=>outcome().includes("revoked")&&!ids.retry.disabled);
assert.equal(ids.count.textContent,0);assert(ids.confirm.disabled);
ids.retry.click();await waitFor(()=>outcome().includes("deny_closed")&&!ids.retry.disabled);
assert.equal(ids.count.textContent,0);
assert.equal(ids.error.textContent,"");
console.log("PASS: served front-end script and live installed API: room, approval, cancellation, retry, controls, audit and effect counter. DOM stub only; no visual rendering.");
