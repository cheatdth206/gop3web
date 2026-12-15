import os
import re


def test_support_assistant_js_preserves_ids_and_no_hardcoded_hex():
    js_path = os.path.join(os.path.dirname(__file__), "..", "static", "js", "support_assistant.js")
    with open(js_path, "r", encoding="utf-8") as f:
        src = f.read()

    required_ids = [
        "dthAssistantLauncher",
        "dthAssistantPanel",
        "dthAssistantTitle",
        "dthAsstToggleTicketBtn",
        "dthAsstCloseBtn",
        "dthAsstFaqBar",
        "dthAsstPricePills",
        "dthAsstFaqToggleBtn",
        "dthAsstFaqDrawer",
        "dthAsstChips",
        "dthAsstMessages",
        "dthAsstTicketForm",
        "dthAsstTicketCancelBtn",
        "dthAsstTicketPhone",
        "dthAsstTicketOrder",
        "dthAsstTicketBody",
        "dthAsstTicketFeedback",
        "dthAsstTicketSubmitBtn",
        "dthAssistantForm",
        "dthAssistantInput",
        "dthAssistantSendBtn",
    ]
    for elem_id in required_ids:
        assert elem_id in src, f"Missing preserved ID {elem_id}"

    assert 'data-asst-chip="' in src
    assert 'data-order-lookup' in src
    assert 'data-faq-idx="' in src
    assert "/api/public/assistant/faq" in src
    assert "/api/public/assistant" in src
    assert "/api/public/support-tickets" in src
    assert "renderSafeReplyNode" in src

    # Ensure injectStyles() contains zero hardcoded hex colors (#...)
    m = re.search(r"function injectStyles\(\)\s*\{(.*?)\n  \}", src, re.S)
    assert m, "injectStyles() not found"
    styles_body = m.group(1)
    # Strip CSS selector IDs like #dthAssistantLauncher and #mobileBottomNav
    css_vals_only = re.sub(r"#[a-zA-Z_-][a-zA-Z0-9_-]*", "", styles_body)
    hex_matches = re.findall(r"#[0-9a-fA-F]{3,8}\b", css_vals_only)
    assert not hex_matches, f"Hardcoded hex found in injectStyles(): {hex_matches}"
