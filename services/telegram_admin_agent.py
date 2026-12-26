"""Staff bot: understands a normal sentence and does what the admin asks, like a colleague would.

The sentence is turned into one of the bot's existing admin commands (``/duyet CODE``, ``/huy CODE``, ``/tim ...``).
That command then runs through the same handler as if the admin had typed it, so:

* every command that changes money, orders or the site still stops at the server-side confirmation card
  (``services.telegram_admin_intents``) and nothing happens until the admin taps Confirm;
* the model never sees order codes, phone numbers or free text. They are swapped for placeholders before
  the model is called and put back by code, and the command it may choose is limited to ``COMMANDS``.
"""
from __future__ import annotations

import html
import logging
import re

from services.search_index import normalize_vi

logger = logging.getLogger(__name__)

_CODE = r"[A-Za-z0-9][A-Za-z0-9_-]{2,63}"
_PHONE = r"(?:\+?84|0)[ .-]?[35789](?:[ .-]?\d){8}"
_FREE = r"[^\n]{1,400}"

# name -> (slash command, argument pattern or None for no argument, changes something?, label for the admin)
COMMANDS: dict[str, tuple[str, str | None, bool, str]] = {
    "approve": ("/duyet", rf"{_CODE}", True, "duyệt thanh toán đơn"),
    "retry": ("/day", rf"{_CODE}", True, "đẩy lại đơn"),
    "complete": ("/hoanthanh", rf"{_CODE}", True, "đánh dấu hoàn tất đơn"),
    "cancel": ("/huy", rf"{_CODE}", True, "hủy đơn"),
    "delete": ("/xoa", rf"{_CODE}", True, "xóa đơn"),
    "edit_target": ("/sua", rf"{_CODE} {_FREE}", True, "đổi link/UID của đơn"),
    "giftcode": ("/giftcode", r"[A-Za-z0-9_-]{2,40}(?: [+-]?\d{1,6})?", True, "chỉnh lượt giftcode"),
    "popup_set": ("/popup", _FREE, True, "đăng popup trên web"),
    "popup_on": ("/popup_on", None, True, "bật popup"),
    "popup_off": ("/popup_off", None, True, "tắt popup"),
    "popup_clear": ("/popup_clear", None, True, "xóa nội dung popup"),
    "bank_scan": ("/bank", None, True, "quét giao dịch ngân hàng"),
    "sync": ("/sync", None, True, "đồng bộ trạng thái đơn với đối tác"),
    "find": ("/tim", rf"{_FREE}", False, "tìm đơn"),
    "customer": ("/khach", rf"{_FREE}", False, "xem khách và điểm LUMI"),
    "order": ("/don", rf"{_CODE}", False, "mở đơn"),
    "orders": ("/don", None, False, "xem trung tâm đơn hàng"),
    "stats": ("/stats", None, False, "xem bảng thống kê"),
    "report": ("/report", None, False, "gửi báo cáo điều hành"),
    "kpi": ("/kpi", None, False, "gửi thẻ KPI"),
    "unmatched": ("/unmatched", None, False, "xem giao dịch chưa khớp"),
    "services": ("/dichvu", None, False, "xem trạng thái dịch vụ"),
    "vouchers": ("/voucher", None, False, "xem voucher"),
    "health": ("/health", None, False, "kiểm tra sức khỏe hệ thống"),
    "popup_status": ("/popup_status", None, False, "xem popup"),
    "lumi": ("/lumi", None, False, "xem LUMI-DTH"),
}
ACTION_NAMES = frozenset(name for name, (_, _, mutates, _) in COMMANDS.items() if mutates)

_ORDER_WORD = r"(?:don|ma don|order|gio hang|gio)"
# Each rule: (regex on folded text, command, needs an order code)
_RULES: tuple[tuple[str, str, bool], ...] = (
    (r"\b(?:duyet|approve|xac nhan thanh toan|chap nhan)\b", "approve", True),
    (r"\b(?:day lai|day don|day sang|push|retry|chay lai|gui lai don)\b", "retry", True),
    (r"\b(?:hoan thanh|hoan tat|danh dau xong|danh dau hoan|set xong|chot xong)\b", "complete", True),
    (r"\b(?:huy|cancel)\b", "cancel", True),
    (r"\b(?:xoa don|xoa ma|delete|xoa vinh vien)\b", "delete", True),
    (r"\b(?:doi link|doi uid|doi ma|sua link|sua uid|sua don|cap nhat link|cap nhat uid)\b", "edit_target", True),
)
# A question that merely mentions these ("lumi mấy lượt?") is conversation, not a request to open the screen.
_TALK_IS_NOT_A_REQUEST = frozenset({"lumi", "services", "vouchers", "stats", "health"})
_STATIC_RULES: tuple[tuple[str, str], ...] = (
    (r"\b(?:bat popup|mo popup|bat thong bao|bat pop up)\b", "popup_on"),
    (r"\b(?:tat popup|dong popup|tat thong bao|tat pop up)\b", "popup_off"),
    (r"\b(?:xoa popup|go popup|xoa noi dung popup)\b", "popup_clear"),
    (r"\b(?:trang thai popup|popup dang|xem popup|popup the nao)\b", "popup_status"),
    (r"\b(?:quet bank|quet ngan hang|doi soat|quet giao dich|kiem tra ngan hang)\b", "bank_scan"),
    (r"\b(?:dong bo don|dong bo trang thai|sync don|dong bo voi doi tac)\b", "sync"),
    (r"\b(?:bao cao|report)\b", "report"),
    (r"\b(?:kpi|the kpi)\b", "kpi"),
    (r"\b(?:thong ke|dashboard|bang dieu khien|tong quan he thong)\b", "stats"),
    (r"\b(?:suc khoe|health|he thong co on|he thong on khong)\b", "health"),
    (r"\b(?:trang thai dich vu|dich vu nao|dich vu dang|bat tat dich vu)\b", "services"),
    (r"\b(?:xem voucher|danh sach voucher|voucher dang)\b", "vouchers"),
    (r"\b(?:lumi|diem khach|thu cung)\b", "lumi"),
    (r"\b(?:trung tam don|danh sach don|don cho|don cho duyet|don pending|don moi)\b", "orders"),
)


def _fold(text: str) -> str:
    return normalize_vi(text)


def extract_code(text: str) -> str:
    from services.telegram_bot import extract_telegram_order_code
    return extract_telegram_order_code(text) or ""


def _phone(text: str) -> str:
    m = re.search(_PHONE, str(text or ""))
    return re.sub(r"[ .-]", "", m.group(0)) if m else ""


def _after(text: str, markers: tuple[str, ...]) -> str:
    """What follows the first marker ("thành", "sang", ":")."""
    for marker in markers:
        m = re.search(marker, text, re.I)
        if m:
            return text[m.end():].strip(" :,-\n\"'“”")
    return ""


def valid(command_name: str, arg: str) -> bool:
    spec = COMMANDS.get(command_name)
    if spec is None:
        return False
    _, pattern, _, _ = spec
    if pattern is None:
        return not arg
    return bool(arg) and re.fullmatch(pattern, arg, re.S) is not None


def plan_from_rules(text: str) -> dict | None:
    """The command a plain sentence asks for, or None when the sentence needs a model or is just talk."""
    raw = str(text or "").strip()
    folded = _fold(raw)
    code = extract_code(raw)
    phone = _phone(raw)
    asking = "?" in raw or re.search(r"\b(?:bao nhieu|may|vay|nao|sao|nhu the|tai sao|co nen|duoc khong)\b", folded)
    for pattern, name, needs_code in _RULES:
        if re.search(pattern, folded):
            if not code:
                if asking:
                    continue  # a question about orders, not an order to act on
                return {"command": name, "arg": "", "missing": "mã đơn"}
            if name == "edit_target":
                value = _after(raw, (r"\b(?:thanh|sang|la|moi)\b\s*:?", r":"))
                value = re.sub(re.escape(code), "", value, flags=re.I).strip(" :")
                return {"command": name, "arg": f"{code} {value}".strip(), "missing": "" if value else "link/UID mới"}
            return {"command": name, "arg": code, "missing": ""}
    gc = re.search(r"\bgift ?code\b\s*([A-Za-z0-9_-]{2,40})?", raw, re.I)
    if gc:
        n = re.search(r"([+-]?\d{1,6})\s*luot|luot\s*([+-]?\d{1,6})|([+-]\d{1,6})", folded)
        code_word = gc.group(1) or ""
        if code_word and normalize_vi(code_word) in ("them", "cong", "tru", "xem", "con", "bao", "nhieu"):
            code_word = ""
        number = next((g for g in (n.groups() if n else ()) if g), "")
        if re.search(r"\b(?:tru|bot|giam)\b", folded) and number and not number.startswith(("+", "-")):
            number = "-" + number
        elif re.search(r"\b(?:cong|them|tang)\b", folded) and number and not number.startswith(("+", "-")):
            number = "+" + number
        if not code_word:
            return {"command": "giftcode", "arg": "", "missing": "mã giftcode"}
        return {"command": "giftcode", "arg": f"{code_word} {number}".strip(), "missing": ""}
    popup = re.search(r"\b(?:dang|dat|viet|cap nhat|tao)\b.{0,12}\b(?:popup|pop up|thong bao)\b", folded)
    if popup:
        body = _after(raw, (r":", r"\b(?:noi dung|la)\b\s*"))
        return {"command": "popup_set", "arg": body, "missing": "" if body else "nội dung popup"}
    for pattern, name in _STATIC_RULES:
        if re.search(pattern, folded) and not (asking and name in _TALK_IS_NOT_A_REQUEST):
            return {"command": name, "arg": "", "missing": ""}
    if code and re.search(r"\b(?:xem|mo|kiem tra|check|chi tiet|tinh trang|trang thai)\b", folded):
        return {"command": "order", "arg": code, "missing": ""}
    if re.search(r"\b(?:tim|tra|kiem|lookup|search)\b", folded):
        query = code or phone or _after(raw, (r"\b(?:tim|tra cuu|tra|kiem tra|kiem)\b\s*(?:don|khach|ma|sdt|so|zalo|uid|username)?\s*:?",))
        if query:
            name = "customer" if re.search(r"\bkhach\b", folded) else "find"
            return {"command": name, "arg": query[:200], "missing": ""}
    if phone and re.search(r"\bkhach\b", folded):
        return {"command": "customer", "arg": phone, "missing": ""}
    return None


# --- Model planner ------------------------------------------------------------------------------------

def _mask(text: str) -> tuple[str, dict[str, str]]:
    """Order codes, phone numbers, links and quoted text out; placeholders in."""
    table: dict[str, str] = {}

    def put(kind, value):
        key = f"{{{kind}{len([k for k in table if k.startswith('{' + kind)]) + 1}}}"
        table[key] = value
        return key

    out = str(text or "")
    out = re.sub(r"https?://\S+", lambda m: put("L", m.group(0)), out)
    out = re.sub(_PHONE, lambda m: put("P", re.sub(r"[ .-]", "", m.group(0))), out)
    out = re.sub(r"[\"“'‘]([^\"”'’]{1,300})[\"”'’]", lambda m: put("T", m.group(1)), out)
    code = extract_code(out)
    if code:
        out = re.sub(re.escape(code), lambda m: put("C", code), out, flags=re.I)
    return out, table


def _unmask(value: str, table: dict[str, str]) -> str:
    for key, real in table.items():
        value = value.replace(key, real)
    return value


def _plan_schema():
    return {"type": "OBJECT", "properties": {
        "reply": {"type": "STRING"},
        "command": {"type": "STRING", "enum": ["none", *COMMANDS]},
        "arg": {"type": "STRING"},
    }, "required": ["reply", "command"]}


def plan_from_model(text: str, history: list[dict], http_post=None) -> dict | None:
    """Ask the configured model which command (if any) the sentence means; returns None when it is not available."""
    try:
        from services.ai_common import call_llm_structured_json, get_telegram_ai_provider_config
        cfg = get_telegram_ai_provider_config()
        if not cfg.get("api_key") or cfg.get("provider") not in ("gemini", "openai"):
            return None
        from services.telegram_conversation import _LIMIT, _provider_turns
        if not _LIMIT.check_and_consume("admin-agent")[0]:
            return None
        masked, table = _mask(text)
        catalog = "\n".join(f"- {name}: {label}" + ("" if pattern is None else " (arg: mã đơn/giá trị)") + (" [THAY ĐỔI, cần admin xác nhận]" if mut else "")
                            for name, (_, pattern, mut, label) in COMMANDS.items())
        obj = call_llm_structured_json(
            provider=cfg["provider"], api_key=cfg["api_key"], model=cfg["model"],
            system_prompt=(
                "Bạn là nhân viên đắc lực của chủ shop DTHub, nói chuyện thân mật, tự nhiên bằng tiếng Việt, xưng mình/bạn, "
                "nhớ ý các lượt trước. Khi chủ shop nhờ việc, chọn ĐÚNG MỘT lệnh trong danh sách; nếu chỉ trò chuyện/hỏi ý kiến thì command=none và trả lời bình thường. "
                "Mã đơn, số điện thoại, link, nội dung trong ngoặc đã được thay bằng {C1}, {P1}, {L1}, {T1}: giữ nguyên các ký hiệu này trong arg, không tự bịa mã. "
                "Nếu thiếu thông tin để làm (thiếu mã đơn...), command=none và hỏi lại ngắn gọn. "
                "reply là câu nói ngắn trước khi làm việc (ví dụ: Ok, mình mở đơn này cho bạn). Không nói đã làm xong; bot sẽ hiện thẻ xác nhận cho việc thay đổi.\n"
                "LỆNH:\n" + catalog),
            messages=_provider_turns(history, masked), json_schema=_plan_schema(),
            timeout=5.0, max_output_tokens=300, temperature=0.4, http_post=http_post)
        name = str(obj.get("command") or "none")
        reply = str(obj.get("reply") or "").strip()[:500]
        if name == "none" or name not in COMMANDS:
            return {"command": "none", "reply": _unmask(reply, table), "arg": "", "missing": ""}
        arg = _unmask(str(obj.get("arg") or "").strip(), table)
        if re.search(r"\{[A-Z]\d+\}", arg):
            return None
        return {"command": name, "arg": arg, "missing": "", "reply": _unmask(reply, table)}
    except Exception as exc:
        logger.warning("Admin agent model unavailable (%s)", type(exc).__name__)
        return None


# --- Entry points ---------------------------------------------------------------------------------------

def is_action_request(text: str) -> bool:
    """Sentences that ask for a change (or a command the old read-only assistant could not do)."""
    plan = plan_from_rules(text)
    return plan is not None and plan["command"] in ACTION_NAMES


def _lead(plan: dict) -> str:
    name = plan["command"]
    label = COMMANDS[name][3]
    arg = plan.get("arg") or ""
    subject = f" <code>{html.escape(arg.split(' ', 1)[0])}</code>" if arg and name in ("approve", "retry", "complete", "cancel", "delete", "edit_target", "order", "giftcode") else ""
    if COMMANDS[name][2]:
        return f"Ok, mình chuẩn bị {label}{subject}. Bạn kiểm tra rồi bấm Xác nhận nhé, chưa có gì thay đổi trước khi bạn bấm."
    return f"Ok, mình {label}{subject} cho bạn đây."


def run(plan: dict, message: dict, *, send_message, run_command) -> dict:
    """Execute a plan: speak first, then run the real command so its own confirmation and checks apply."""
    chat_id = (message.get("chat") or {}).get("id")
    name = plan["command"]
    if plan.get("missing"):
        send_message(chat_id, f"Mình làm được việc này, nhưng còn thiếu <b>{html.escape(plan['missing'])}</b>. Bạn gửi thêm giúp mình nhé.")
        return {"ok": True, "handled": True, "is_admin": True, "action": "admin_agent_need_more"}
    arg = str(plan.get("arg") or "").strip()
    if not valid(name, arg):
        send_message(chat_id, "Mình chưa hiểu rõ phần giá trị bạn muốn dùng. Bạn nói lại hoặc dùng lệnh <code>/help</code> nhé.")
        return {"ok": True, "handled": True, "is_admin": True, "action": "admin_agent_bad_arg"}
    command_line = (COMMANDS[name][0] + (" " + arg if arg else "")).strip()
    spoken = html.escape(str(plan.get("reply") or "").strip())
    if spoken and COMMANDS[name][2]:
        spoken += "\nBạn kiểm tra rồi bấm Xác nhận nhé, chưa có gì thay đổi trước khi bạn bấm."
    send_message(chat_id, spoken or _lead(plan))
    synthetic = {k: message[k] for k in ("from", "chat", "message_id", "date") if k in message}
    synthetic["text"] = command_line
    if run_command is None:
        return {"ok": True, "handled": True, "is_admin": True, "action": "admin_agent_planned", "command": command_line}
    result = run_command(synthetic)
    return {**(result if isinstance(result, dict) else {}), "handled": True, "is_admin": True, "action": "admin_agent_command", "command": command_line}


def handle(message: dict, question: str, *, send_message, run_command, history_fn=None, http_post=None) -> dict | None:
    """Rules first, then the model; None when the sentence is plain conversation for the caller to continue."""
    plan = plan_from_rules(question)
    if plan is None:
        # The model is only asked when the sentence points at a real order or customer; plain chat and
        # site questions never cost an extra model call.
        if not (extract_code(question) or _phone(question)):
            return None
        history = history_fn() if history_fn else []
        plan = plan_from_model(question, history, http_post=http_post)
        if plan is not None and plan["command"] == "none":
            return None
    if plan is None:
        return None
    return run(plan, message, send_message=send_message, run_command=run_command)
