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
        Line("Mình đang tràn năng lượng luôn! Chơi bắt vệ tinh không {name}?", "fire"),
        Line("Hôm nay ba vệ tinh quay nhanh hơn mọi ngày đó, thấy không?", "fire"),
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
    (r"\bdon hang\b|\bthanh toan\b|\bhoan tien\b|\bho tro\b|\bnap\b", [
        Line("Chuyện đơn hàng thì mục Hỗ trợ trong bot trả lời chuẩn hơn mình. Mình lo phần dễ thương thôi!", "wink"),
    ]),
    (r"\bchoi\b|\bgame\b", [
        Line("Chơi chứ! Bấm nút Chơi rồi bắt vệ tinh đang sáng nhé.", "fire"),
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


STREAK_LINES = [
    Line("{streak} ngày liền {name} ghé thăm mình đó! Mình để dành một cái ôm thật to.", "love"),
    Line("Chuỗi {streak} ngày rồi nè. Giữ phong độ nha {name}!", "proud"),
]


def pick(state: dict, message: str = "", avoid=()) -> Line:
    """A line that fits the state and the topic, and was not just said."""
    pool: list[Line] = []
    if state["mood"] != "asleep":
        plain = _plain(message)
        pool = next((lines for pattern, lines in BY_TOPIC if re.search(pattern, plain)), [])
    streak = state.get("streak", 0)
    values = {"name": state["nickname"], "level": state["level"], "title": state["title"],
              "points": state["points"], "streak": streak, **state["stats"]}
    fitting = BY_MOOD[state["mood"]]
    if streak >= 3 and state["mood"] in ("calm", "energetic"):
        fitting = fitting + STREAK_LINES
    options = [Line(_fill(line.text, values), line.emotion) for line in (pool or fitting)]
    said = set(avoid)
    fresh = [line for line in options if line.text not in said]
    if not fresh and pool:
        return pick(state, "", avoid)
    return random.choice(fresh or options)


def _fill(text: str, values: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda match: str(values[match.group(1)]), text)
