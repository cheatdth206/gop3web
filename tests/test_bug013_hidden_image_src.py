"""BUG-013: actual hidden image markup must not request the page as an image."""
from html.parser import HTMLParser
import pytest


class FindIds(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found={}
    def handle_starttag(self,tag,attrs):
        values=dict(attrs)
        if values.get("id"):
            self.found[values["id"]]=(tag,values)


@pytest.mark.parametrize("path,img_id,hidden_id",[
    ("/tra-cuu","dthVietQrFullscreenImg","dthVietQrModal"),
    ("/tao-ten-ki-tu-dac-biet-lien-quan","ytHeroImg","ytThumbResult"),
])
def test_rendered_images_no_empty_src_and_hidden_until_result(monkeypatch,path,img_id,hidden_id):
    from app import app
    monkeypatch.setenv("FEATURE_BANK_AND_ORDER_DEEPLINKS","true")
    response=app.test_client().get(path)
    assert response.status_code==200
    parser=FindIds()
    parser.feed(response.get_data(as_text=True))
    tag,attrs=parser.found[img_id]
    assert tag=="img" and "src" not in attrs
    assert attrs["alt"]
    assert "hidden" in parser.found[hidden_id][1]
