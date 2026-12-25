"""What the shop sells.

The catalog is code because every item needs its own model and effect in ``static/js/lumi``. Only the
price is data: staff can override it in /admin, and each purchase records the price that was paid.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from services.lumi.rules import TICKS

FREE_SKINS = {
    "light": "Bento Gốc",
    "anime-paper": "Sakura Locket",
    "dark": "Arena Cyber",
    "holo": "Liquid Holo",
}


@dataclass(frozen=True)
class Item:
    code: str
    name: str
    kind: str  # food | care | aura | accessory | skin
    price: int
    text: str
    gains: dict = field(default_factory=dict)  # stat -> displayed points, exp -> EXP
    daily: bool = False  # free once a day, never stored

    @property
    def permanent(self) -> bool:
        return self.kind in ("aura", "accessory", "skin")

    @property
    def ticks(self) -> dict:
        return {name: value * TICKS for name, value in self.gains.items() if name != "exp"}


ITEMS = {item.code: item for item in (
    Item("star_milk", "Sữa Sao Mỗi Ngày", "food", 0, "Phần ăn miễn phí, mỗi ngày một ly.",
         {"fullness": 20, "exp": 3}, daily=True),
    Item("locket_candy", "Kẹo Locket Gold", "food", 8, "Ngọt lịm, no bụng và vui hẳn lên.",
         {"fullness": 25, "happiness": 10, "exp": 8}),
    Item("star_mochi", "Bánh Mochi Sao", "food", 4, "Món ăn vặt mềm dẻo, giá nhẹ nhàng.",
         {"fullness": 18, "exp": 3}),
    Item("arena_fire", "Lửa Liên Quân", "food", 12, "Bùng cháy tinh thần thi đấu.",
         {"happiness": 20, "energy": 15, "exp": 12}),
    Item("qr_battery", "Pin Siêu Tốc VietQR", "food", 10, "Quét một cái là đầy năng lượng.",
         {"energy": 40, "exp": 6}),
    Item("galaxy_foam", "Bọt Tắm Ngân Hà", "care", 6, "Tắm thêm một lượt, không cần chờ.",
         {"happiness": 18, "energy": 5, "exp": 5}),
    Item("aura_sakura", "Hào Quang Sakura", "aura", 45, "Cánh hoa 4D bay quanh LUMI."),
    Item("aura_galaxy", "Hào Quang Ngân Hà", "aura", 70, "Vòng xoáy sao tím xanh."),
    Item("aura_pulse", "Hào Quang Tesseract", "aura", 90, "Lõi 4D đập theo nhịp thở."),
    Item("bow_sakura", "Nơ Sakura", "accessory", 35, "Chiếc nơ hồng cài trên đỉnh sao."),
    Item("visor_neon", "Kính Neon 4D", "accessory", 60, "Kính game thủ ánh ngọc."),
    Item("scarf_gold", "Khăn Hoàng Kim", "accessory", 50, "Khăn choàng viền vàng."),
    Item("skin_midnight", "Hoàng Kim Đêm", "skin", 120, "Skin độc quyền đen vàng."),
    Item("skin_mint", "Bạc Hà Pha Lê", "skin", 100, "Skin độc quyền xanh ngọc."),
)}


def skin_name(code: str) -> str:
    return FREE_SKINS.get(code) or ITEMS[code].name
