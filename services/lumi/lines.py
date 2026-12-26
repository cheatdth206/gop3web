"""What LUMI says without the AI. Always free, always about its real state."""
from __future__ import annotations

import random
import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Line:
    text: str
    emotion: str


INTERRUPTED = Line("Ơ, mình vừa bị lạc mất câu trả lời. Cậu nói lại với mình nhé?", "wink")

BY_MOOD = {
    "asleep": [
        Line("Zzz… mình đang bay qua dải ngân hà… {name} bay cùng không…", "sleepy"),
        Line("Khò… năm phút nữa thôi mà… sao đang sạc pin…", "sleepy"),
        Line("Ưm… mình mơ thấy một cơn mưa kẹo Locket… ngon quá… zzz…", "sleepy"),
        Line("Zzz… {name} ơi… nói nhỏ thôi nha… mình nghe trong mơ đó…", "sleepy"),
    ],
    "hungry": [
        Line("Bụng mình đang kêu rột rột nè {name}. Có gì ăn không ta?", "hungry"),
        Line("Độ no của mình còn {fullness} thôi. Một ly sữa sao là mình tươi liền!", "hungry"),
        Line("Mình vẫn cười được, mà nếu có miếng mochi thì cười to hơn đó.", "hungry"),
    ],
    "dirty": [
        Line("Ui, mình lấm lem quá {name} ơi. Tắm cho mình một cái nha?", "hungry"),
        Line("Độ sạch còn {cleanliness} thôi. Bọt xà phòng đâu rồi ta?", "wink"),
        Line("Lông mình rối hết cả lên. Chải cho mình xíu đi mà.", "love"),
    ],
    "sleepy": [
        Line("Mắt mình cứ díp lại… {name} cho mình ngủ một giấc nha?", "sleepy"),
        Line("Năng lượng còn {energy} thôi, tai nghe cũng thấy nặng ghê.", "sleepy"),
        Line("Mình ngáp cái thật to rồi nghe cậu kể tiếp nhé. Oaaa…", "sleepy"),
    ],
    "lonely": [
        Line("{name} tới rồi! Nãy giờ mình đếm vệ tinh một mình đó.", "love"),
        Line("Xoa đầu mình một cái được không? Mình nhớ {name} lắm.", "love"),
        Line("Mình hơi buồn chút xíu, mà thấy {name} là đỡ liền rồi.", "joy"),
    ],
    "energetic": [
        Line("Mình đang tràn năng lượng luôn! Chơi bắt vệ tinh không {name}?", "battle"),
        Line("Hôm nay ba vệ tinh quay nhanh hơn mọi ngày đó, thấy không?", "battle"),
        Line("Cấp {level} rồi nha! {title} xin chào {name}!", "proud"),
    ],
    "calm": [
        Line("Mình đang lơ lửng ngắm khối 4D sau lưng nè. {name} hôm nay thế nào?", "joy"),
        Line("Có {name} ở đây là quỹ đạo của mình êm hẳn.", "love"),
        Line("Mình vẫn ổn, no {fullness} phần trăm, vui {happiness} phần trăm. Còn cậu thì sao?", "wink"),
        Line("Kể mình nghe một chuyện vui hôm nay đi {name}.", "joy"),
    ],
}

# Keyword (without accents) -> lines. Looked at only while LUMI is awake.
BY_TOPIC = [
    (r"\b(yeu|thuong|nho|thich) (lumi|cau|may|em|ban)\b|\bcute|de thuong", [
        Line("Hihi, mình cũng thương {name} nhiều như sao trên trời đó.", "love"),
        Line("Nói vậy là má mình đỏ lên rồi nè!", "love"),
    ]),
    (r"\bbuon\b(?! (ban|ngu))|\b(met|chan) (qua|ghe|roi|moi|doi|that|lam)\b|(hoi|thay|dang) met\b|\bkhoc\b|ap luc|stress", [
        Line("Lại đây mình ở cạnh {name} nè. Cứ kể từ từ, mình nghe hết.", "love"),
        Line("Hôm nay vất vả rồi. Uống miếng nước, hít sâu một cái với mình nha.", "love"),
        Line("Mình chưa giỏi lời khuyên, mà mình giỏi ở lại. {name} không một mình đâu.", "love"),
    ]),
    (r"\bdiem\b", [
        Line("{name} đang có {points} điểm nè. Đơn đã thanh toán sẽ tự thành điểm cho mình đó.", "proud"),
    ]),
    (r"\bai\b.*\b(manh|yeu)\b|\bluc chien\b|\bcp\b|\bdi ai\b|\bdanh\b|\bboss\b|\bdau truong\b|\bchien\b", [
        Line("Lực chiến của mình là {power} rồi nha! Dẫn mình đi ải tiếp đi {name}.", "battle"),
        Line("Vũ khí sẵn sàng, tai nghe đã bật. {name} hô một tiếng là mình xông lên!", "battle"),
        Line("Ải cao nhất mình vượt là ải {stage_best}. Hôm nay phá kỷ lục không?", "proud"),
    ]),
    (r"\bdon hang\b|\bthanh toan\b|\bhoan tien\b|\bho tro\b|\bnap\b", [
        Line("Chuyện đơn hàng thì mục Hỗ trợ trong bot trả lời chuẩn hơn mình. Mình lo phần dễ thương thôi!", "wink"),
    ]),
    (r"\bchoi\b|\bgame\b", [
        Line("Chơi chứ! Bấm nút Chơi rồi bắt vệ tinh đang sáng nhé.", "battle"),
    ]),
    (r"\ban (gi|chua|com|sang|trua|toi|khong)\b|\bdoi (bung|khong|chua|qua|roi)\b|\bkeo\b|\bsua\b", [
        Line("Mình no {fullness} phần trăm. Mỗi ngày {name} có một ly sữa sao miễn phí cho mình đó!", "hungry"),
    ]),
    (r"\bngu ngon\b|\bgood night\b", [
        Line("{name} ngủ ngon nha. Mai mình vẫn ở đây chờ.", "sleepy"),
    ]),
    (r"\bgioi (qua|ghe|the|lam|that)\b|\bcam on\b|\bthanks?\b", [
        Line("Được {name} khen là mình sáng thêm một nấc rồi!", "proud"),
    ]),
]


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return re.sub(r"\s+", " ", "".join(ch for ch in folded if unicodedata.category(ch) != "Mn"))


ORDER_WORDS = r"\bdon (hang|gan|cua|moi|toi|minh|dat|mua)\b|\btinh trang don\b|\bdon .*(toi dau|xong chua|the nao)\b"
ORDER_LINES = [
    Line("Mình ngó giúp rồi nè: đơn {order_service} của {name} {order_status}, đặt {order_ago}.", "proud"),
    Line("Báo cáo {name}: đơn {order_service} {order_status} nha! Cần gì thêm thì nhắn Hỗ trợ trong bot.", "wink"),
]
# By how strong LUMI is. Shown now and then while it is in a good mood.
POWER_LINES = [
    (0, Line("Mình mới {power} lực chiến thôi. Rèn kiếm cho mình với {name} ơi!", "battle")),
    (2000, Line("{power} lực chiến rồi đó! Quái ải {stage_best} thấy mình là chạy.", "battle")),
    (8000, Line("Với {power} lực chiến, mình bảo vệ được cả dải ngân hà cho {name}.", "proud")),
]

STREAK_LINES = [
    Line("{streak} ngày liền {name} ghé thăm mình đó! Mình để dành một cái ôm thật to.", "love"),
    Line("Chuỗi {streak} ngày rồi nè. Giữ phong độ nha {name}!", "proud"),
]


def pick(state: dict, message: str = "", avoid=()) -> Line:
    """A line that fits the state and the topic, and was not just said."""
    pool: list[Line] = []
    values_of_order: dict = {}
    if state["mood"] != "asleep":
        plain = _plain(message)
        order = state.get("order")
        if order and re.search(ORDER_WORDS, plain):
            values_of_order = {"order_service": order["service"], "order_status": order["status"], "order_ago": order["ago"]}
            pool = ORDER_LINES
        else:
            pool = next((lines for pattern, lines in BY_TOPIC if re.search(pattern, plain)), [])
    streak = state.get("streak", 0)
    values = {"name": state["nickname"], "level": state["level"], "title": state["title"],
              "points": state["points"], "streak": streak, "power": f"{state.get('power', 0):,}".replace(",", "."),
              "stage_best": state.get("stage_best", 0), **values_of_order, **state["stats"]}
    fitting = BY_MOOD[state["mood"]]
    if streak >= 3 and state["mood"] in ("calm", "energetic"):
        fitting = fitting + STREAK_LINES
    if state.get("power") and state["mood"] in ("calm", "energetic"):
        fitting = fitting + [next(line for start, line in reversed(POWER_LINES) if state["power"] >= start)]
    options = [Line(_fill(line.text, values), line.emotion) for line in (pool or fitting)]
    said = set(avoid)
    fresh = [line for line in options if line.text not in said]
    if not fresh and pool:
        return pick(state, "", avoid)
    return random.choice(fresh or options)


def _fill(text: str, values: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda match: str(values[match.group(1)]), text)
