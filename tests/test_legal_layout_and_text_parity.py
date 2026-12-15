import html as html_mod
import json
import os
import re
from html.parser import HTMLParser


class _MainTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_main = False
        self.main_depth = 0
        self.skip_tag = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        ad = dict(attrs)
        if tag == "main" and ad.get("id") == "legalArticleMain":
            self.in_main = True
            self.main_depth = 1
            return
        if self.in_main:
            if tag == "main":
                self.main_depth += 1
            if tag in ("script", "style"):
                self.skip_tag += 1

    def handle_endtag(self, tag):
        if self.in_main:
            if tag in ("script", "style") and self.skip_tag > 0:
                self.skip_tag -= 1
            if tag == "main":
                self.main_depth -= 1
                if self.main_depth == 0:
                    self.in_main = False

    def handle_data(self, data):
        if self.in_main and self.skip_tag == 0:
            self.parts.append(data)


def _extract_main_text(raw_html: str) -> str:
    ext = _MainTextExtractor()
    ext.feed(raw_html)
    return re.sub(r"\s+", " ", html_mod.unescape(" ".join(ext.parts))).strip()


def test_legal_routes_use_unified_cirralto_and_preserve_text():
    import app as app_mod

    baseline_path = (
        r"C:\Users\HUONG LY\.gemini\antigravity\brain\bb29acd5-6845-41bf-948d-95dea27aba73"
        r"\scratch\legal_text_baseline.json"
    )
    assert os.path.exists(baseline_path)
    with open(baseline_path, "r", encoding="utf-8") as f:
        baseline = json.load(f)

    removed_badges = {
        "/privacy": "TUÂN THỦ NGHỊ ĐỊNH 13/2023/NĐ-CP ",
        "/terms": "ĐIỀU KHOẢN SỬ DỤNG DỊCH VỤ ",
        "/refund-policy": "MINH BẠCH BẢO HÀNH & HOÀN TIỀN ",
    }
    footer_tail = (
        " Chính sách Quyền riêng tư • Điều khoản Dịch vụ • Chính sách Bảo hành & Hoàn tiền "
        "© 2026 DTHub • Tuân thủ Nghị định 13/2023/NĐ-CP về Bảo vệ Dữ Liệu Cá Nhân"
    )
    footer_tail_lower = (
        " Chính sách Quyền riêng tư • Điều khoản Dịch vụ • Chính sách Bảo hành & Hoàn tiền "
        "© 2026 DTHub • Tuân thủ Nghị định 13/2023/NĐ-CP về Bảo vệ Dữ liệu Cá nhân"
    )

    expected_sections = {
        "/privacy": ["sec-tldr", "sec-1", "sec-2", "sec-3", "sec-4", "sec-5", "sec-6", "sec-tools", "sec-8"],
        "/terms": ["sec-tldr", "sec-1", "sec-2", "sec-3", "sec-4", "sec-5", "sec-6"],
        "/refund-policy": ["sec-tldr", "sec-1", "sec-2", "sec-3", "sec-4", "sec-5"],
    }

    client = app_mod.app.test_client()
    for path, sec_ids in expected_sections.items():
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "legal_terms_cirralto.css" in body
        assert 'class="cirralto-shell"' in body
        assert "legal-hero-badge" not in body
        for sid in sec_ids:
            assert f'id="{sid}"' in body

        expected_text = baseline[path]
        badge = removed_badges[path]
        if expected_text.startswith(badge):
            expected_text = expected_text[len(badge):]
        for tail in (footer_tail, footer_tail_lower):
            if expected_text.endswith(tail):
                expected_text = expected_text[:-len(tail)]

        actual_text = _extract_main_text(body)
        assert actual_text == expected_text, f"Legal text mismatch on {path}"
