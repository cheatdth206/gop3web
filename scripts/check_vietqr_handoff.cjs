const fs=require('fs'),vm=require('vm'),assert=require('assert');
const src=fs.readFileSync('static/js/app.js','utf8');
const code=src.slice(src.indexOf('const DTH_VIETQR_APP_CODES ='),src.indexOf('function renderOrderNotifyActions',src.indexOf('const DTH_VIETQR_APP_CODES =')));
const state={urls:[],copies:[],toasts:[]};
const fixture={order_id:'LKQA0001',account_number:'QA00000001',bank_bin:'970454',bank_id:'970454',content:'QA memo + 123',amount:30000,status:'PENDING',expires_at_ms:Date.now()+600000};
const stub={value:'',style:{},focus(){},select(){},setSelectionRange(){},remove(){}};
const ctx=vm.createContext({URL,URLSearchParams,Date,document:{activeElement:null,createElement:()=>stub,body:{appendChild(){}},execCommand:()=>{state.copies.push(stub.value);return true}},window:{location:{origin:'https://example.test',assign:u=>state.urls.push(u)}},gCurrentOrder:fixture,showToast:(...a)=>state.toasts.push(a),copyToClipboard:t=>state.copies.push(t)});
vm.runInContext(code,ctx);
for(const [name,app] of [['MBBank','mb'],['Vietcombank','vcb'],['Techcombank','tcb']]){
 vm.runInContext('openBankingApp('+JSON.stringify(name)+')',ctx);
 const u=new URL(state.urls.at(-1));
 assert.equal(u.host,'dl.vietqr.io');assert.equal(u.searchParams.get('app'),app);assert.equal(u.searchParams.get('ba'),'QA00000001@vccb');assert.equal(u.searchParams.get('am'),'30000');assert.equal(u.searchParams.get('tn'),fixture.content);assert.equal(u.searchParams.get('url'),'https://example.test/');assert.equal(state.copies.at(-1),fixture.content);
}
for(const [name,url] of [['MoMo','momo://'],['ZaloPay','zalopay://']]){vm.runInContext('openBankingApp('+JSON.stringify(name)+')',ctx);assert.equal(state.urls.at(-1),url)}
let prev=state.urls.length;
for(const patch of [{bank_bin:'970422'},{bank_bin:'',bank_id:''},{account_number:''},{amount:-1},{amount:2.5},{status:'COMPLETED'},{expires_at_ms:Date.now()-1}]){
 ctx.gCurrentOrder={...fixture,...patch};vm.runInContext('openBankingApp("MBBank")',ctx);assert.equal(state.urls.length,prev,JSON.stringify(patch));
}
ctx.gCurrentOrder=fixture;ctx.document.execCommand=()=>false;vm.runInContext('openBankingApp("MBBank")',ctx);assert.equal(state.copies.at(-1),fixture.content);assert.equal(state.urls.length,prev+1);
console.log('PASS: 13 synthetic bank-link, copy, expiry, status and parameter checks');
