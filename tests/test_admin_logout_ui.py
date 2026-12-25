"""Run the real logout UI function against synthetic response outcomes."""
from pathlib import Path
import shutil
import subprocess


def test_logout_only_clears_credentials_on_success_or_already_expired():
    node = shutil.which("node")
    assert node, "Node is required to verify the actual Admin UI logout handler"
    source = Path("static/js/admin_core.js").read_text(encoding="utf-8")
    start = source.index("  async function performAdminLogout(btn)")
    end = source.index("  function initGlobalButtons()", start)
    actual = source[start:end]
    harness = r"""
const assert = require("assert");
let gRedirecting, eventLog, button, status;
const window = {location:{replace(url){eventLog.push(["redirect",url]);}}};
function clearAdminToken(){eventLog.push(["clear"]);}
function showToast(msg,kind){eventLog.push(["toast",msg,kind]);}
async function adminFetch(url, opts){
  assert.strictEqual(url, "/api/admin/logout");
  assert.strictEqual(opts.method, "POST");
  if(status !== 200){const err = new Error("synthetic failure"); err.status = status; throw err;}
  return {ok:true};
}
""" + actual + r"""
(async()=>{
  for (const response of [200,401,503,409]) {
    status=response; gRedirecting=false; eventLog=[]; button={disabled:false};
    await performAdminLogout(button);
    if(response===200 || response===401){
      assert.deepStrictEqual(eventLog,[["clear"],["redirect","/admin/login?logged_out=1"]]);
      assert.strictEqual(gRedirecting,true);
    }else{
      assert.deepStrictEqual(eventLog,[["toast","synthetic failure","error"]]);
      assert.strictEqual(gRedirecting,false);
      assert.strictEqual(button.disabled,false);
    }
  }
  console.log("PASS: logout success, expired, persistence failure, conflict");
})().catch(err => { console.error(err); process.exitCode=1; });
"""
    proc = subprocess.run([node, "-e", harness], text=True, capture_output=True, timeout=20)
    assert proc.returncode == 0, proc.stderr
    assert "PASS: logout success, expired, persistence failure, conflict" in proc.stdout
