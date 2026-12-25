"""Runtime JS tests for public search typo regression; no external network."""
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parent.parent


def node(script):
    if not shutil.which("node"):
        pytest.skip("Node runtime required")
    subprocess.run(["node", "-e", script], cwd=ROOT, check=True)


def test_actual_command_palette_typo_search_preserves_exact_ranking_and_rejects_noise():
    node(r"""
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const window={location:{pathname:'/'},localStorage:{getItem(){return null}}};
const ctx=vm.createContext({window,document:{readyState:'loading',addEventListener(){}}});
vm.runInContext(fs.readFileSync('static/js/search_index.js','utf8'),ctx);
vm.runInContext(fs.readFileSync('static/js/command_palette.js','utf8'),ctx);
const search=window.DTHCmdK.search;
assert(search('locket').some(x=>/locket/i.test(x.title)));
for(const typo of ['lcoket','lockt','lokcet']) {
  const results=search(typo);
  assert(results.length>0,typo);
  assert(/locket/i.test(results[0].title),JSON.stringify(results[0]));
}
assert.equal(search('qqzzxxvvnn').length,0);
assert.equal(search('!!!').length,0);
assert(search('tra cuu').length>0);
""")


def test_actual_hero_submit_routes_lcoket_without_replacing_existing_link_order_paths():
    node(r"""
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const listeners={};
const form={dataset:{},addEventListener(type,cb){listeners[type]=cb}};
const field={value:'',addEventListener(){}};
const attrs=new Set();
const root={classList:{contains:v=>attrs.has(v),add:v=>attrs.add(v),remove:v=>attrs.delete(v),toggle(v,on){if(on)attrs.add(v);else attrs.delete(v)}},dataset:{},setAttribute(){}};
const location={pathname:'/',href:'https://dth206.vercel.app/',search:'',hash:''};
const selected=[];
const window={location,switchTab:key=>selected.push(key),detectMxhPlatformFromUrl:()=>null};
const doc={body:root,documentElement:root,readyState:'complete',getElementById:id=>id==='heroQuickSearchForm'?form:id==='heroQuickSearchInput'?field:null,querySelector(){return null},querySelectorAll(){return []},addEventListener(){}};
const ctx=vm.createContext({window,location,document:doc,innerWidth:800,URL,URLSearchParams,history:{replaceState(){}},addEventListener(){},setTimeout(){},clearTimeout(){}});
vm.runInContext(fs.readFileSync('static/js/public_validation.js','utf8'),ctx);
vm.runInContext(fs.readFileSync('static/js/landing_refresh.js','utf8'),ctx);
function submit(value){field.value=value;listeners.submit({preventDefault(){}})}
submit('lcoket');assert.equal(selected.at(-1),'locket');
submit('locket');assert.equal(selected.at(-1),'locket');
submit('LKQA1234');assert.equal(location.href,'/tra-cuu?order=LKQA1234');
submit('https://locket.cam/example');assert(location.href.startsWith('/?tab=locket&prefill='));
""")
