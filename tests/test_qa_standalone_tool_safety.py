import shutil
import subprocess
from pathlib import Path

import pytest

from app import app
from routes import orders
from services import partners


@pytest.mark.parametrize("amount", ["10000.5", -10000, True, "1.2.3", 50000001])
def test_pool_rejects_bad_create_amount(amount):
    r = app.test_client().post("/api/pool/create", json={
        "title": "QA test", "service_type": "hotlike", "package_name": "Sample only",
        "target_value": "123456789", "creator_phone": "0912345678", "goal_amount": amount,
    })
    assert r.status_code == 400


def test_pool_rejects_unknown_service_and_invalid_target():
    c = app.test_client()
    base = {"title": "QA test", "package_name": "Sample only", "target_value": "12abc34", "creator_phone": "0912345678", "goal_amount": 10000}
    assert c.post("/api/pool/create", json={**base, "service_type": "unknown"}).status_code == 400
    assert c.post("/api/pool/create", json={**base, "service_type": "hotlike"}).status_code == 400
    assert c.post("/api/pool/create", json={**base, "service_type": "mxh", "target_value": "http://127.0.0.1/"}).status_code == 400
    assert c.get("/api/admin/pool-pots").status_code in (401, 403)


def test_hotlike_backend_exception_is_unverified(monkeypatch):
    orders._UID_CHECK_CACHE.clear()
    orders._UID_CHECK_RATE.clear()
    def fail(**kwargs):
        raise RuntimeError("provider offline")
    monkeypatch.setattr(partners, "fetch_mother_uid_profile", fail)
    c = app.test_client()
    assert c.get("/api/hotlike/check-uid?uid=12abc456789").status_code == 400
    result = c.get("/api/hotlike/check-uid?uid=123456789&mode=fire")
    assert result.status_code == 200
    assert result.get_json()["verified"] is False
    assert "chưa xác minh" in result.get_json()["note"].lower()


def test_mod_zip_guarded_normalize_and_merge():
    root = Path(__file__).resolve().parent.parent
    script = r"""
    const assert = require('assert/strict');
    const JSZip = require('./static/vendor/jszip.min.js');
    const n = require('./static/js/mod/zip_normalizer.js');
    const m = require('./static/js/mod/zip_merger.js');
    (async () => {
      const zip = new JSZip();
      zip.file('Resources/Config/a.txt', 'safe');
      const raw = await zip.generateAsync({type:'uint8array'});
      const norm = await n.normalizeZipArchive(raw);
      assert.equal(norm.entriesMap.get('Resources/Config/a.txt').length, 4);
      assert.throws(() => n.assertArchiveBytes({size: 64 * 1024 * 1024 + 1}));
      assert.throws(() => n.assertZipBudget({forEach(cb) { cb('a', {_data:{uncompressedSize:128*1024*1024+1}}); }}));
      assert.throws(() => n.assertZipBudget({forEach(cb) { cb('a', {unsafeOriginalName:'../a',_data:{uncompressedSize:1}}); }}));
      await assert.rejects(() => n.normalizeZipArchive(new Uint8Array([1,2,3])));
      const merged = await m.mergeModPackages([{bytes:raw}, {bytes:raw}]);
      assert(merged.outputBytes.byteLength > 0);
      await assert.rejects(() => m.mergeModPackages(Array.from({length:13},()=>({bytes:raw}))));
    })().catch(e => { console.error(e); process.exit(1); });
    """
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js not installed")
    proc = subprocess.run([node, "-e", script], cwd=root, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
