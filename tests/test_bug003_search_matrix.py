"""BUG-003 / BUG-007: the real hero form and command palette, run in Node."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parent.parent

SCRIPT = r"""
const fs=require('node:fs'),vm=require('node:vm');
const listeners={},opened=[],tabs=[];
const form={dataset:{},addEventListener(t,cb){listeners[t]=cb},insertAdjacentElement(){}};
const field={value:'',addEventListener(){}};
const overlay={dataset:{},hidden:true};
const attrs=new Set();
const root={classList:{contains:v=>attrs.has(v),add:v=>attrs.add(v),remove:v=>attrs.delete(v),toggle(v,on){on?attrs.add(v):attrs.delete(v)}},dataset:{},setAttribute(){},getAttribute(){return null}};
const location={pathname:'/',href:'START',search:'',hash:''};
const window={location,localStorage:{getItem(){return null}},switchTab:k=>tabs.push(k)};
const byId={heroQuickSearchForm:form,heroQuickSearchInput:field,dthCmdkOverlay:overlay};
const document={body:root,documentElement:root,readyState:'loading',getElementById:id=>byId[id]||null,querySelector(){return null},querySelectorAll(){return []},addEventListener(t,cb){if(t==='DOMContentLoaded')ready.push(cb)}};
const ready=[];
const ctx=vm.createContext({window,location,document,innerWidth:800,URL,URLSearchParams,history:{replaceState(){}},addEventListener(){},setTimeout(){},clearTimeout(){}});
for(const f of ['public_validation','search_index','command_palette','landing_refresh']) vm.runInContext(fs.readFileSync(`static/js/${f}.js`,'utf8'),ctx);
const search=window.DTHCmdK.search;
document.readyState='complete';
// landing_refresh.js registers on DOMContentLoaded or runs at once; call whatever is pending.
window.DTHCmdK={open:q=>opened.push(q)};
ready.forEach(cb=>{try{cb()}catch(e){}});
const out=JSON.parse(process.argv[1]).map(q=>{
  location.href='START';tabs.length=0;opened.length=0;field.value=q;
  listeners.submit({preventDefault(){}});
  return {q,href:location.href,tab:tabs.at(-1)||'',palette:opened.length>0,top:(search(q)[0]||{}).url||'',count:search(q).length,urls:search(q).map(x=>x.url)};
});
console.log(JSON.stringify(out));
"""


def run(*queries):
    if not shutil.which("node"):
        pytest.skip("Node runtime required")
    done = subprocess.run(["node", "-e", SCRIPT, json.dumps(queries)], cwd=ROOT, check=True, capture_output=True, text=True)
    return json.loads(done.stdout)


def one(query):
    return run(query)[0]


@pytest.mark.parametrize("query,tab", [
    ("premium", "premium"), ("Premium Netflix", "premium"), ("netflix", "premium"), ("canva", "premium"),
    ("PREMIUM", "premium"), ("locket", "locket"), ("liên quân", "hotlike"), ("tiktok", "mxh"),
    ("chung sức", "chungsuc"), ("nạp tiền", "nap"),
])
def test_hero_service_keyword_opens_its_tab(query, tab):
    r = one(query)
    assert (r["tab"], r["href"]) == (tab, "START")


@pytest.mark.parametrize("query", ["prepaid", "csgo2024", "ttlive99", "Gcash12", "HLABCDEF"])
def test_hero_never_jumps_to_lookup_for_text_that_only_looks_like_a_code(query):
    r = one(query)
    assert r["href"] == "START"
    assert r["palette"]


def test_palette_offers_the_lookup_when_the_code_is_ambiguous():
    for r in run("csgo2024", "HLABCDEF", "lkug5x86"):
        assert r["top"] == "/tra-cuu?order=" + r["q"].upper()
    for r in run("prepaid", "Gcash12"):
        assert not any(u.startswith("/tra-cuu?order=") for u in r["urls"])


@pytest.mark.parametrize("query,order", [
    ("LKUG5X86", "LKUG5X86"), ("#LKUG5X86", "LKUG5X86"), ("#lkug5x86", "LKUG5X86"), ("HLABCD12", "HLABCD12"),
    ("GC0A1B2C3D", "GC0A1B2C3D"), ("CART123456", "CART123456"), ("CART12AB56-2", "CART12AB56-2"),
    ("0912345678", "0912345678"),
])
def test_real_order_code_or_phone_goes_to_lookup(query, order):
    r = one(query)
    assert r["href"] == "/tra-cuu?order=" + order
    assert r["top"] == "/tra-cuu?order=" + order


@pytest.mark.parametrize("query", ["<script>alert(1)</script>", "x" * 300])
def test_noise_is_not_found_without_error(query):
    r = one(query)
    assert (r["href"], r["tab"], r["palette"], r["count"]) == ("START", "", True, 0)


def test_blank_query_does_nothing():
    r = one("   ")
    assert (r["href"], r["tab"], r["palette"]) == ("START", "", False)


@pytest.mark.parametrize("query,url", [
    ("vip", "/dac-quyen-vip"), ("VIP", "/dac-quyen-vip"),
    ("tra cứu", "/tra-cuu"), ("đơn hàng", "/tra-cuu"),
    ("bảo hành", "/chinh-sach-hoan-tien"), ("hoàn tiền", "/chinh-sach-hoan-tien"),
    ("hotline", "/?view=support#khac"), ("hỗ trợ", "/?view=support#khac"), ("liên hệ", "/?view=support#khac"),
])
def test_info_keyword_opens_the_same_page_from_hero_and_palette(query, url):
    r = one(query)
    assert r["href"] == url
    assert r["top"] == url


def test_info_pages_exist():
    from app import app

    client = app.test_client()
    for path in ("/dac-quyen-vip", "/tra-cuu", "/chinh-sach-hoan-tien", "/?view=support"):
        assert client.get(path).status_code == 200, path
