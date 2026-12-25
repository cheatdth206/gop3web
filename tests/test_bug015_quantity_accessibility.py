"""BUG-015: quantity feedback retains true limits and remains outside stepper."""
from pathlib import Path
import re
import shutil
import subprocess

import pytest

ROOT=Path(__file__).resolve().parent.parent


def test_mxh_quantity_live_message_runtime_and_correction():
    if not shutil.which("node"):
        pytest.skip("Node runtime required")
    script=r"""
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const src=fs.readFileSync('static/js/app.js','utf8');
const val=src.slice(src.indexOf('function setInputValidationState('),src.indexOf('function refreshAllCurrencyDisplays('));
const code=src.slice(src.indexOf('function parsePositiveWholeNumber('),src.indexOf('async function handleMxhSubmit('));
const attr={};const input={id:'mxhQtyInput',value:'',parentElement:null,closest:()=>null,
 classList:{add(){},remove(){}},setAttribute(k,v){attr[k]=v}};
const error={hidden:true,textContent:''};
const document={getElementById(id){return id==='mxhQtyInput'?input:id==='mxhQtyError'?error:null}};
const ctx=vm.createContext({document,window:{},gMxhSelectedService:{name:'QA',service_id:'qa',min:250,max:12345,price_per_unit:1},
 isCommentService:()=>false,roundMxhUnitPrice:x=>x,applyVipDiscountVnd:x=>x,getMxhTotalHeroBox:()=>null,
 cleanMxhRadioName:()=> 'QA',syncMxhQtyPresets(){}});
vm.runInContext(val+code,ctx);
function change(value){input.value=value;vm.runInContext('updateMxhSummary()',ctx)}
for(const invalid of ['','0','249','12346','250.5','1e3','-1']) {
 change(invalid);assert.equal(attr['aria-invalid'],'true',invalid);assert.equal(error.hidden,false);
 assert.match(error.textContent,/số nguyên từ 250 đến 12\.345 lượt/);
}
for(const valid of ['250','1000','12345']) {
 change(valid);assert.equal(attr['aria-invalid'],'false',valid);assert.equal(error.hidden,true);assert.equal(error.textContent,'');
}
change('12');ctx.gMxhSelectedService={name:'QA FIX',service_id:'fixed',min:500,max:500,price_per_unit:1,is_fixed_qty:true};
change('500');assert.equal(attr['aria-invalid'],'false');assert.equal(error.hidden,true);
"""
    subprocess.run(["node","-e",script],cwd=ROOT,check=True)


def test_mxh_qty_error_markup_under_stepper_and_submit_cart_use_same_message():
    from app import app
    html=app.test_client().get("/?tab=mxh").get_data(as_text=True)
    input_tag=re.search(r'<input[^>]+id="mxhQtyInput"[^>]*>',html)
    assert input_tag and 'aria-describedby="mxhQtyHint mxhQtyError"' in input_tag.group(0)
    assert re.search(r'id="mxhQtyPlus"[^>]*>[^<]*</button></div>\s*<p id="mxhQtyError"[^>]*role="alert"[^>]*hidden',html)
    src=(ROOT/"static/js/app.js").read_text(encoding="utf-8")
    assert src.count('setMxhQuantityValidationState(qtyInput, false, minQ, maxQ)')==2
