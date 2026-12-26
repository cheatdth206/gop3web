"""What the shop sells and what a pet can wear.

The catalog is code because every item needs its own model, palette or effect in ``static/js/lumi``. Only the
price is data: staff can override it in /admin, and each purchase records the price that was paid.

Skins have a theme, a rarity and one passive perk (see ``services.lumi.perks``). A skin is bought with points,
crafted from skin shards found on expeditions, or both; mythic skins are only crafted or given by staff.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from services.lumi import arsenal
from services.lumi.rules import TICKS
from services.lumi.skin_registry import SETS, SKIN_REGISTRY

RARITIES = ("common", "rare", "epic", "legendary", "mythic")
RARITY_NAMES = {"common": "Thường", "rare": "Hiếm", "epic": "Sử thi", "legendary": "Huyền thoại", "mythic": "Thần thoại"}

THEMES = {
    "classic": "Cổ điển",
    "cyber": "Cyberpunk",
    "myth": "Thần thoại",
    "royal": "Hoàng gia",
    "cosmos": "Vũ trụ",
    "element": "Nguyên tố",
    "festival": "Lễ hội",
    **{f"set{number}": name for number, name, *_ in SETS},
}

SHARD = "skin_shard"
COIN, STONE, ESSENCE, EGG, TICKET = "star_coin", "forge_stone", "essence_4d", "gacha_egg", "sweep_ticket"
FIRST_FORM = SKIN_REGISTRY[0]  # everybody has #001
SKIN_PRICE = {"common": 40, "rare": 120, "epic": 260, "legendary": 600}
CRAFT_COST = {"common": 10, "rare": 25, "epic": 50, "legendary": 100, "mythic": 200}

FREE_SKINS = {
    "light": "Bento Gốc",
    "anime-paper": "Sakura Locket",
    "dark": "Arena Cyber",
    "holo": "Liquid Holo",
    FIRST_FORM.code: FIRST_FORM.name,
}
FREE_SKIN_META = {  # theme, rarity, perk
    "light": ("classic", "common", ()),
    "anime-paper": ("classic", "common", ("happiness", 3)),
    "dark": ("cyber", "common", ("energy", 3)),
    "holo": ("cyber", "rare", ("exp", 5)),
    FIRST_FORM.code: ("set1", "common", ()),
}
# What living with a form gives, by its element. Fighting strength is counted in ``services.lumi.hero``.
FORM_PERK = {"light": "quest", "fire": "exp", "thunder": "energy", "ice": "cleanliness", "dark": "loot"}
FORM_PERK_VALUE = {"common": 2, "rare": 4, "epic": 8, "mythic": 12}


@dataclass(frozen=True)
class Item:
    code: str
    name: str
    kind: str  # food | care | tool | aura | accessory | skin | weapon | mount | gem | egg | ticket | material
    price: int
    text: str
    gains: dict = field(default_factory=dict)  # stat -> displayed points, exp -> EXP
    daily: bool = False  # free once a day, never stored
    buff: tuple = ()  # (percent of extra EXP, seconds)
    mood: tuple = ()  # (emotion, seconds): a temporary look
    battle: tuple = ()  # (stat, percent, seconds): stronger in fights for a while
    theme: str = ""
    rarity: str = ""
    perk: tuple = ()  # (kind, value) of a skin
    buyable: bool = True

    @property
    def permanent(self) -> bool:
        return self.kind in ("tool", "aura", "accessory", "skin", "weapon", "mount")

    @property
    def sold(self) -> bool:
        return self.buyable and not self.daily and self.kind != "material"

    @property
    def form(self) -> bool:
        """One of the 100 forms of ``SKIN_REGISTRY``: hatched or unlocked with its own shards, never crafted."""
        return self.kind == "skin" and self.theme.startswith("set")

    @property
    def craft(self) -> int:
        return CRAFT_COST[self.rarity] if self.kind == "skin" and not self.form else 0

    @property
    def ticks(self) -> dict:
        return {name: value * TICKS for name, value in self.gains.items() if name != "exp"}


def _skin(code, name, theme, rarity, perk, text) -> Item:
    return Item(code, name, "skin", SKIN_PRICE.get(rarity, 0), text, theme=theme, rarity=rarity, perk=perk,
                buyable=rarity != "mythic")


ITEMS = {item.code: item for item in (
    # --- Food ---
    Item("star_milk", "Sữa Sao Mỗi Ngày", "food", 0, "Phần ăn miễn phí, mỗi ngày một ly.",
         {"fullness": 20, "exp": 3}, daily=True),
    Item("star_onigiri", "Cơm Nắm Sao", "food", 3, "Nắm cơm nhỏ, chắc bụng và rẻ.",
         {"fullness": 15, "exp": 2}),
    Item("star_mochi", "Bánh Mochi Sao", "food", 4, "Món ăn vặt mềm dẻo, giá nhẹ nhàng.",
         {"fullness": 18, "exp": 3}),
    Item("locket_candy", "Kẹo Locket Gold", "food", 8, "Ngọt lịm, no bụng và vui hẳn lên.",
         {"fullness": 25, "happiness": 10, "exp": 8}),
    Item("qr_battery", "Pin Siêu Tốc VietQR", "food", 10, "Quét một cái là đầy năng lượng.",
         {"energy": 40, "exp": 6}),
    Item("arena_fire", "Súp Hot Lửa", "food", 12, "Bùng cháy tinh thần: thêm 12% công trong 30 phút.",
         {"happiness": 20, "energy": 15, "exp": 12}, battle=("atk", 12, 1800)),
    Item("holo_tea", "Trà Sữa Holo", "food", 12, "Trân châu cầu vồng: thêm 12% máu trong 30 phút.",
         {"fullness": 15, "happiness": 22, "exp": 10}, battle=("hp", 12, 1800)),
    Item("moon_ramen", "Mì Trăng Khuyết", "food", 14, "Tô mì nóng, no lâu và tỉnh người.",
         {"fullness": 35, "energy": 10, "exp": 9}),
    Item("cosmic_sushi", "Sushi Vũ Trụ", "food", 22, "Ngon đến mức LUMI cười suốt nửa tiếng.",
         {"fullness": 30, "happiness": 12, "exp": 10}, mood=("joy", 1800)),
    Item("royal_cake", "Bánh Kem Hoàng Gia", "food", 35, "Cao cấp: thêm 50% EXP trong 2 giờ.",
         {"fullness": 40, "happiness": 20, "exp": 20}, buff=(50, 7200)),
    Item("phoenix_feast", "Tiệc Phượng Hoàng", "food", 60, "Thượng hạng: no căng, thêm 50% EXP trong 4 giờ.",
         {"fullness": 100, "energy": 30, "happiness": 30, "exp": 30}, buff=(50, 14400), mood=("battle", 3600)),
    # --- Bath and grooming ---
    Item("scent_soap", "Xà Phòng Thơm", "care", 3, "Bọt thơm cho một lần rửa nhanh.",
         {"cleanliness": 30, "happiness": 4, "exp": 2}),
    Item("galaxy_foam", "Bọt Tắm Ngân Hà", "care", 6, "Tắm thêm một lượt, không cần chờ.",
         {"cleanliness": 45, "happiness": 18, "energy": 5, "exp": 5}),
    Item("herbal_gel", "Sữa Tắm Thảo Mộc", "care", 9, "Sạch sâu, thơm mùi lá rừng.",
         {"cleanliness": 55, "energy": 5, "exp": 5}),
    Item("star_spa", "Spa Tinh Vân Cao Cấp", "care", 30, "Sạch tinh, thư giãn, thêm 25% EXP trong 2 giờ.",
         {"cleanliness": 100, "happiness": 25, "exp": 15}, buff=(25, 7200), mood=("love", 3600)),
    Item("soft_brush", "Bàn Chải Lông Sao", "tool", 40, "Mua một lần, chải mỗi 30 phút.",
         {"cleanliness": 12, "happiness": 8, "exp": 2}),
    # --- Auras and accessories ---
    Item("aura_sakura", "Hào Quang Sakura", "aura", 45, "Cánh hoa 4D bay quanh LUMI.", rarity="rare"),
    Item("aura_galaxy", "Hào Quang Ngân Hà", "aura", 70, "Vòng xoáy sao tím xanh.", rarity="epic"),
    Item("aura_pulse", "Hào Quang Tesseract", "aura", 90, "Lõi 4D đập theo nhịp thở.", rarity="epic"),
    Item("bow_sakura", "Nơ Sakura", "accessory", 35, "Chiếc nơ hồng cài trên đỉnh sao.", rarity="common"),
    Item("visor_neon", "Kính Neon 4D", "accessory", 60, "Kính game thủ ánh ngọc.", rarity="rare"),
    Item("scarf_gold", "Khăn Hoàng Kim", "accessory", 50, "Khăn choàng viền vàng.", rarity="rare"),
    # --- Skins ---
    Item("skin_midnight", "Hoàng Kim Đêm", "skin", 120, "Skin độc quyền đen vàng.",
         theme="royal", rarity="epic", perk=("quest", 10)),
    Item("skin_mint", "Bạc Hà Pha Lê", "skin", 100, "Skin độc quyền xanh ngọc.",
         theme="element", rarity="rare", perk=("cleanliness", 5)),
    _skin("skin_glitch", "Glitch Runner", "cyber", "rare", ("loot", 5), "Lỗi ảnh neon hồng lam đầy cá tính."),
    _skin("skin_neon_ronin", "Neon Ronin", "cyber", "epic", ("energy", 10), "Kiếm khách ánh đèn đêm."),
    _skin("skin_chrome", "Chrome Overdrive", "cyber", "legendary", ("exp", 15), "Thân thép gương, lõi quá tải."),
    _skin("skin_moon_rabbit", "Thỏ Ngọc", "myth", "rare", ("happiness", 5), "Ánh trăng ngà và tai hồng."),
    _skin("skin_jade_dragon", "Long Thần Ngọc Bích", "myth", "legendary", ("loot", 15), "Vảy ngọc, mắt rồng."),
    _skin("skin_phoenix", "Phượng Hoàng Lửa", "myth", "mythic", ("exp", 20), "Tái sinh trong tro lửa đỏ vàng."),
    _skin("skin_pearl", "Công Nương Ngọc Trai", "royal", "rare", ("daily_exp", 4), "Trắng ngọc ánh hồng."),
    _skin("skin_velvet", "Nhung Tím Hoàng Gia", "royal", "epic", ("quest", 10), "Áo nhung tím viền vàng."),
    _skin("skin_imperial", "Hoàng Đế Kim Quang", "royal", "legendary", ("quest", 15), "Vàng ròng của ngai vàng."),
    _skin("skin_comet", "Sao Chổi", "cosmos", "rare", ("energy", 5), "Đuôi băng xanh xé trời."),
    _skin("skin_nebula", "Tinh Vân", "cosmos", "epic", ("loot", 10), "Mây sao tím hồng cuộn xoáy."),
    _skin("skin_blackhole", "Hố Đen", "cosmos", "mythic", ("loot", 20), "Đen tuyệt đối, viền sự kiện cam."),
    _skin("skin_ember", "Than Hồng", "element", "common", ("fullness", 3), "Nguyên tố Lửa ấm áp."),
    _skin("skin_tide", "Sóng Biển", "element", "common", ("cleanliness", 3), "Nguyên tố Nước mát lành."),
    _skin("skin_leaf", "Lá Non", "element", "common", ("happiness", 3), "Nguyên tố Mộc tươi xanh."),
    _skin("skin_storm", "Lôi Điện", "element", "rare", ("energy", 5), "Nguyên tố Sét vàng chớp."),
    _skin("skin_frost", "Băng Tinh", "element", "epic", ("fullness", 10), "Nguyên tố Băng trong suốt."),
    _skin("skin_tet", "Đèn Lồng Tết", "festival", "epic", ("daily_exp", 8), "Đỏ may mắn, vàng phát lộc."),
    _skin("skin_mid_autumn", "Trung Thu", "festival", "rare", ("exp", 5), "Đèn ông sao đêm rằm."),
    _skin("skin_xmas", "Giáng Sinh", "festival", "rare", ("happiness", 5), "Đỏ, xanh và tuyết trắng."),
    _skin("skin_halloween", "Bí Ngô Ma Mị", "festival", "rare", ("quest", 5), "Cam bí ngô, mắt đèn lồng."),
    # --- Material ---
    Item(SHARD, "Mảnh Trang Phục", "material", 0, "Ghép đủ mảnh để chế tạo skin."),
    # --- Adventure ---
    Item(EGG, "Trứng Sao 4D", "egg", 15, "Ấp ra hóa hình, vũ khí hoặc thú cưỡi."),
    Item(TICKET, "Vé Càn Quét Ải", "ticket", 3, "Quét ngay một ải đã đạt 3 sao, không cần đánh lại."),
    Item(COIN, "Xu Sao", "material", 0, "Tiền trong game để rèn, nâng sao và góp bang."),
    Item(STONE, "Đá Rèn", "material", 0, "Cường hóa vũ khí từ +1 đến +15."),
    Item(ESSENCE, "Tinh Hoa 4D", "material", 0, "Đổi mảnh hóa hình và vũ khí ở tiệm xoay vòng."),
    *(Item(f"{code}_{level}", f"{name} Cấp {level}", "gem", 0, "Khảm vào vũ khí.", buyable=False)
      for code, (name, *_) in arsenal.GEMS.items() for level in range(1, arsenal.GEM_LEVELS + 1)),
    *(Item(weapon.code, weapon.name, "weapon", 0, weapon.text, rarity=weapon.rarity, buyable=False)
      for weapon in arsenal.WEAPONS.values()),
    *(Item(mount.code, mount.name, "mount", 0, mount.text, rarity=mount.rarity, buyable=False)
      for mount in arsenal.MOUNTS.values()),
    *(Item(skin.code, skin.name, "skin", 0, skin.text, theme=f"set{skin.set_no}", rarity=skin.rarity,
           perk=(FORM_PERK[skin.element], FORM_PERK_VALUE[skin.rarity]), buyable=False)
      for skin in SKIN_REGISTRY[1:]),
)}

ALL_SKINS = tuple(FREE_SKINS) + tuple(code for code, item in ITEMS.items() if item.kind == "skin")


def skin_name(code: str) -> str:
    return FREE_SKINS.get(code) or ITEMS[code].name


def skin_meta(code: str) -> tuple[str, str, tuple]:
    """Theme, rarity and perk of any skin, free or not. An unknown code counts as the original."""
    if code in FREE_SKIN_META:
        return FREE_SKIN_META[code]
    item = ITEMS.get(code)
    if item is None or item.kind != "skin":
        return FREE_SKIN_META["light"]
    return item.theme, item.rarity, item.perk
