"""Local QR and downloader boundary tests, no provider traffic."""
import base64
import io
import pytest
from PIL import Image
from app import app
from services import http_pool


def test_qr_generated_locally_without_outbound(monkeypatch):
    import requests
    def fail(*args, **kwargs):
        pytest.fail("Unexpected external request for QR generation")
    monkeypatch.setattr(requests, "get", fail)
    monkeypatch.setattr(requests, "post", fail)
    r = app.test_client().post("/api/tools/qr-generate", json={
        "content": "Dữ liệu QA riêng tư", "color": "#142034", "background": "#ffffff"
    })
    assert r.status_code == 200
    assert "no-store" in r.headers["Cache-Control"]
    body = r.get_json()
    assert body["success"] and body["image_url"].startswith("data:image/png;base64,")
    im = Image.open(io.BytesIO(base64.b64decode(body["image_url"].split(",",1)[1])))
    assert im.format == "PNG" and im.width == im.height and im.width >= 200


@pytest.mark.parametrize("params", [
    {"content": ""},
    {"content": []},
    {"content": "x"*1501},
    {"content": "💳"*1500},
    {"content": "QA", "color":"invalid"},
    {"content": "QA", "color":"#FFFFFF","background":"#FFFFFF"},
    {"content": "QA", "color":"#EEEEEE","background":"#FFFFFF"},
    {"content": "QA", "color":"#FFFFFF","background":"#000000"},
])
def test_qr_rejects_invalid_colors_and_content(params):
    r=app.test_client().post("/api/tools/qr-generate",json=params)
    assert r.status_code in (400,413) and r.get_json()["success"] is False


@pytest.mark.parametrize("play", ["", None, "javascript:alert(1)", "https://user:pw@example.test/x.mp4"])
def test_tiktok_invalid_upstream_media_is_not_success(monkeypatch,play):
    class Mock:
        status_code=200
        def json(self):
            return {"code":0,"data":{"title":"QA","play":play}}
    monkeypatch.setattr(http_pool,"pooled_get",lambda *a,**k: Mock())
    r=app.test_client().post("/api/tools/tiktok-download",json={"url":"https://vt.tiktok.com/QA_TEST/"})
    assert r.status_code==502 and r.get_json()["success"] is False
