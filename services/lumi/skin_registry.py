"""SKIN_REGISTRY: the 100 forms of LUMI, as data.

One star, one engine: a form is a material (one of eight shader modes), a palette, a list of parts and a
sparkle. ``static/js/lumi/parts.js`` builds the parts, ``body.js`` paints the material. The browser gets the same
table as ``static/js/lumi/registry.js``, written by ``scripts/build_lumi_registry.py``; a test keeps the two equal.

A part is ``type:style[:colour[:colour[:count]]]``. ``PARTS`` lists every type and style the engine knows, so a
typing error is found by the tests and not by a customer.
"""
from __future__ import annotations

from dataclasses import dataclass

ELEMENTS = {  # code: name, colour
    "light": ("Quang", "FAC10A"),
    "fire": ("Hỏa", "F97316"),
    "thunder": ("Lôi", "6366F1"),
    "ice": ("Băng", "0EA5E9"),
    "dark": ("Ám", "7C3AED"),
}
COUNTERS = {"fire": "ice", "ice": "thunder", "thunder": "light", "light": "dark", "dark": "fire"}  # hits +25%

SETS = (  # number, name, short name, what the chapter is called
    (1, "Hoàng Kim & Thương Hiệu DTHub", "Hoàng Kim", "Thành Phố Hoàng Kim"),
    (2, "Chiến Thần Đấu Trường Liên Quân", "Đấu Trường", "Đấu Trường Rực Lửa"),
    (3, "Thần Thoại Long Tộc & Thánh Thú", "Long Tộc", "Long Cốc Thánh Thú"),
    (4, "Mecha Cyber & Công Nghệ Tương Lai", "Mecha", "Đô Thị Mecha 2077"),
    (5, "Tiên Hiệp & Thần Thoại Phương Đông", "Tiên Hiệp", "Tiên Sơn Vạn Kiếm"),
    (6, "Ma Giới & Bóng Đêm", "Ma Giới", "Vực Thẳm Ma Giới"),
    (7, "Vũ Trụ & Thiên Hà", "Vũ Trụ", "Dải Ngân Hà Lạc"),
    (8, "Nguyên Tố & Thần Linh Tự Nhiên", "Nguyên Tố", "Thánh Điện Nguyên Tố"),
    (9, "Anime, Idol & Trendy", "Trendy", "Sân Khấu Idol"),
    (10, "Chí Tôn Tối Thượng", "Chí Tôn", "Ngai Vàng Chí Tôn"),
)

SHADERS = ("gloss", "gold", "holo", "magma", "frost", "carbon", "nebula", "void")
SHADER_NAMES = {
    "gloss": "Mochi Gloss", "gold": "Brushed Gold Metal", "holo": "Liquid Holographic Iridescent",
    "magma": "Magma Glow", "frost": "Frost Crystal Translucent", "carbon": "Carbon Cyber Neon",
    "nebula": "Nebula Galaxy", "void": "Void Blackhole Eclipse",
}

PARTS = {
    "horns": ("dragon", "demon", "deer", "bull", "unicorn", "branch"),
    "ears": ("cat", "fox", "tiger", "deer"),
    "wings": ("feather", "mech", "dragon", "bat", "butterfly", "flame", "energy", "crystal"),
    "tails": ("fox", "dragon", "phoenix", "comet"),
    "cape": ("royal", "cloud", "silk", "vampire", "scarf"),
    "head": ("crown", "helmet", "winged", "astro", "wizard", "hood", "chef", "pirate", "detective", "pharaoh",
             "mandarin", "onmyoji", "taoist", "circlet", "laurel", "crest", "headband", "hairpin", "icecrown",
             "trident", "plume", "thunder", "cosmic"),
    "pads": ("plate", "leather", "crystal", "gundam", "spike"),
    "back": ("ring", "clock", "gears", "drums", "sun", "moon", "swords", "armillary", "zodiac", "tesseract",
             "eclipse", "banner", "shell", "quiver", "backpack", "nimbus", "aurora"),
    "ride": ("cloud", "sword", "wheels", "throne", "vortex", "runes"),
    "face": ("glasses", "visor", "mask", "eyepatch", "round", "stars", "led", "seal"),
    "orbit": ("orbs", "petals", "planets", "papers", "rocks", "pearls", "bolts", "hearts", "ingots", "ice", "bubbles",
              "fireflies", "stars", "locks", "rotors", "binary", "koi", "snow", "gems", "sparks", "smoke", "sand"),
    "hand": ("gourd", "ladle", "mic", "magnifier", "wand", "trophy", "compass", "katana", "shield", "cauldron",
             "heartframe", "shuriken", "equalizer", "teacup", "fists"),
    "chest": ("vip", "reactor", "beads", "tie", "scan", "core", "text"),
}
COUNTED = {"wings", "tails", "orbit", "back", "hand"}


@dataclass(frozen=True)
class Skin:
    no: int
    name: str
    rarity: str  # common | rare | epic | mythic
    element: str
    shader: str
    star: str     # body
    glow: str     # its own light
    tip: str      # colour towards the five tips
    armor: str    # headphones, engine
    parts: tuple
    fx: tuple     # effect, colour, colour
    text: str

    @property
    def code(self) -> str:
        return f"lumi_{self.no:03d}"

    @property
    def set_no(self) -> int:
        return (self.no - 1) // 10 + 1

    def public(self) -> dict:
        return {"no": self.no, "code": self.code, "name": self.name, "set": self.set_no, "rarity": self.rarity,
                "element": self.element, "shader": self.shader, "star": self.star, "glow": self.glow,
                "tip": self.tip, "armor": self.armor, "parts": [part_of(text) for text in self.parts],
                "fx": {"kind": self.fx[0], "colors": list(self.fx[1:])}, "text": self.text}


def part_of(text: str) -> dict:
    fields = text.split(":")
    part = {"t": fields[0], "s": fields[1]}
    for name, value in zip(("a", "b"), fields[2:4]):
        if value:
            part[name] = value
    if len(fields) > 4:
        part["n"] = int(fields[4])
    return part


C, R, E, M = "common", "rare", "epic", "mythic"
QUANG, HOA, LOI, BANG, AM = "light", "fire", "thunder", "ice", "dark"

SKIN_REGISTRY = tuple(Skin(number, *row) for number, row in enumerate((
    # --- 1. Hoàng Kim & Thương Hiệu DTHub ---
    ("Sao Mochi Bento Gốc", C, QUANG, "gloss", "FFC11E", "D97706", "FFD75E", "4F46E5",
     ("chest:text:4F46E5:FFFFFF",), ("star", "FAC10A", "FFFFFF"),
     "Ngôi sao vàng nguyên bản, tai nghe Indigo và huy hiệu D."),
    ("Chiến Binh VietQR Tốc Biến", C, LOI, "carbon", "14B8A6", "0F766E", "34D399", "3730A3",
     ("pads:plate:4F46E5:34D399", "chest:scan:34D399", "face:visor:34D399"), ("bolt", "34D399", "FFFFFF"),
     "Giáp lục lăng xanh ngọc, vòng tia quét chạy khắp người."),
    ("Hoàng Tử Locket Gold", R, QUANG, "gold", "FAC10A", "B45309", "FFE08A", "9F1239",
     ("head:crown:FAC10A:F0315F", "hand:heartframe:FF8FAE:FAC10A"), ("heart", "F0315F", "FAC10A"),
     "Vàng bóng như gương, vương miện ngọc và khung ảnh trái tim."),
    ("Sứ Giả Liquid Holographic", E, QUANG, "holo", "E9E4FF", "8B5CF6", "A5F3FC", "6D28D9",
     ("wings:butterfly:C4B5FD:67E8F9:1", "orbit:bubbles:F0ABFC:67E8F9:8"), ("bubble", "F0ABFC", "67E8F9"),
     "Ngọc trai cầu vồng, đổi sắc theo từng góc nhìn."),
    ("Tổng Tài VIP Bạch Kim", R, QUANG, "gold", "E5E7EB", "94A3B8", "FFFFFF", "111827",
     ("cape:royal:FFFFFF:FAC10A", "face:glasses:FAC10A:111827", "chest:vip:FAC10A:111827"), ("spark", "FAC10A", "FFFFFF"),
     "Áo choàng trắng viền vàng, kính gọng và huy hiệu VIP."),
    ("Thần Tài Phát Lộc DTH", E, QUANG, "gloss", "DC2626", "991B1B", "FACC15", "B45309",
     ("head:mandarin:1F2937:FACC15", "pads:plate:DC2626:FACC15", "orbit:ingots:FACC15:FDE68A:7"), ("star", "FACC15", "DC2626"),
     "Mũ cánh chuồn, giáp đỏ kim tuyến và mưa thỏi vàng."),
    ("Hộ Vệ Khiên Bảo Mật 0-OTP", R, LOI, "carbon", "10B981", "047857", "6EE7B7", "064E3B",
     ("hand:shield:34D399:ECFDF5", "face:visor:6EE7B7", "orbit:locks:34D399:FFFFFF:4"), ("spark", "34D399", "ECFDF5"),
     "Khiên lục giác lục bảo và những ổ khóa ánh sáng."),
    ("Chúa Tể Flash Sale", E, LOI, "magma", "FB923C", "EA580C", "FDE047", "7C2D12",
     ("back:clock:FDE047:EA580C", "orbit:bolts:FDE047:FB923C:6", "pads:spike:FB923C:FDE047"), ("bolt", "FDE047", "FB923C"),
     "Tia chớp cam vàng, vòng đồng hồ đếm ngược sau lưng."),
    ("Ông Hoàng Top Đại Gia", M, QUANG, "gold", "F5B301", "92400E", "FFF3BF", "581C87",
     ("ride:throne:FAC10A:7E22CE", "cape:royal:6B21A8:FAC10A", "head:crown:FAC10A:BAE6FD", "orbit:gems:BAE6FD:FAC10A:6"),
     ("star", "FAC10A", "BAE6FD"), "Ngai vàng lơ lửng, áo choàng quý tộc, vương miện kim cương."),
    ("Thực Thể Tối Cao DTH-206", M, QUANG, "holo", "FACC15", "4F46E5", "818CF8", "312E81",
     ("back:tesseract:FACC15:6366F1", "back:ring:6366F1:FACC15", "chest:text:FACC15:312E81", "orbit:gems:6366F1:FACC15:8"),
     ("spark", "FACC15", "818CF8"), "Tinh thể vàng chàm 4D đa tầng, vòng cổ tự DTH 24/7."),
    # --- 2. Chiến Thần Đấu Trường Liên Quân ---
    ("Tân Binh Đấu Trường", C, HOA, "gloss", "F59E0B", "B45309", "FDBA74", "92400E",
     ("cape:scarf:DC2626:991B1B", "head:headband:94A3B8:DC2626", "pads:leather:92400E:D6A36B"), ("spark", "DC2626", "FDBA74"),
     "Khăn choàng đỏ, băng trán thép và giáp vai da."),
    ("Kiếm Thánh Ánh Sáng", R, QUANG, "gold", "E2E8F0", "CA8A04", "FFFFFF", "64748B",
     ("wings:feather:FFFFFF:FDE68A:1", "face:seal:FACC15", "pads:plate:E2E8F0:FACC15"), ("star", "FFFFFF", "FDE68A"),
     "Giáp bạc, đôi cánh lông vũ và ấn thánh trên trán."),
    ("Sát Thủ Bóng Đêm", R, AM, "carbon", "3B1D6E", "6D28D9", "A78BFA", "1E1033",
     ("face:mask:1E1033:A78BFA", "hand:shuriken:A78BFA:4C1D95:2", "orbit:smoke:7C3AED:1E1033:2"), ("spark", "A78BFA", "7C3AED"),
     "Bịt mặt tím than, phi tiêu tím và hai dải khói."),
    ("Xạ Thủ Thần Tiễn", C, LOI, "gloss", "22C55E", "15803D", "BBF7D0", "14532D",
     ("head:hood:15803D:86EFAC", "back:quiver:92400E:FACC15"), ("spark", "86EFAC", "FACC15"),
     "Mũ trùm ngọc lục, ống tên trên lưng."),
    ("Pháp Sư Thời Không", R, BANG, "nebula", "4338CA", "3730A3", "67E8F9", "1E1B4B",
     ("head:wizard:3730A3:FACC15", "ride:runes:67E8F9:818CF8"), ("star", "67E8F9", "FACC15"),
     "Mũ phù thủy tinh tú, vòng ma pháp dưới chân."),
    ("Đấu Sĩ Cuồng Nộ Hot Lửa", E, HOA, "magma", "EF4444", "DC2626", "FDBA74", "7F1D1D",
     ("wings:flame:F97316:FDE047:1", "hand:fists:F97316:FDE047:2", "head:headband:7F1D1D:FDE047"), ("flame", "F97316", "FDE047"),
     "Thân đỏ cam bốc lửa, nắm đấm rực hào quang."),
    ("Trợ Thủ Tinh Linh Rừng", C, BANG, "gloss", "5EEAD4", "0D9488", "A7F3D0", "115E59",
     ("ears:deer:5EEAD4:FBCFE8", "head:laurel:4ADE80:F9A8D4", "orbit:fireflies:86EFAC:5EEAD4:8"), ("petal", "86EFAC", "F9A8D4"),
     "Tai nai ngọc bích, vòng hoa và hạt sáng xanh."),
    ("Tướng Quân Thiết Giáp", R, HOA, "gold", "9CA3AF", "7F1D1D", "D1D5DB", "374151",
     ("head:helmet:4B5563:DC2626", "horns:bull:FACC15:B45309", "pads:plate:4B5563:FACC15"), ("spark", "FACC15", "DC2626"),
     "Đại giáp nặng, sừng mũ trụ vàng hình chữ U."),
    ("Quán Quân Cao Thủ Tinh Anh", E, LOI, "gold", "7C3AED", "5B21B6", "C4B5FD", "FACC15",
     ("back:banner:7C3AED:FACC15", "pads:crystal:A78BFA:FACC15", "head:crown:FACC15:8B5CF6"), ("star", "A78BFA", "FACC15"),
     "Giáp tím hoàng gia đính bảo ngọc, cờ hiệu sau lưng."),
    ("Đại Chiến Thần Thách Đấu", M, QUANG, "gold", "FBBF24", "B45309", "FEF3C7", "7C2D12",
     ("wings:feather:FACC15:FFFBEB:3", "pads:spike:FACC15:DC2626", "head:winged:FACC15:FFFFFF", "back:nimbus:FDE047"),
     ("star", "FACC15", "FFFFFF"), "Giáp vàng rồng nổi, sáu cánh hoàng kim rực rỡ."),
    # --- 3. Thần Thoại Long Tộc & Thánh Thú ---
    ("Tiểu Hỏa Long", C, HOA, "gloss", "F97316", "C2410C", "FDBA74", "9A3412",
     ("horns:dragon:FDE68A:F59E0B", "tails:dragon:EF4444:FDE047:1"), ("flame", "FB923C", "FDE047"),
     "Sừng rồng con, đuôi đốm lửa, vảy đỏ cam."),
    ("Thanh Long Đông Hải", E, BANG, "frost", "2DD4BF", "0F766E", "A5F3FC", "115E59",
     ("horns:deer:FACC15:FDE68A", "tails:dragon:14B8A6:A5F3FC:1", "ride:cloud:CFFAFE:67E8F9", "orbit:bubbles:A5F3FC:FFFFFF:6"),
     ("bubble", "A5F3FC", "2DD4BF"), "Vảy ngọc bích, sừng hươu vàng, mây nước vây quanh."),
    ("Bạch Hổ Chiến Thần", E, LOI, "gold", "F1F5F9", "64748B", "CBD5E1", "0F172A",
     ("ears:tiger:F1F5F9:0F172A", "pads:spike:CBD5E1:0F172A", "orbit:bolts:FFFFFF:A5B4FC:6", "face:seal:0F172A"),
     ("bolt", "FFFFFF", "A5B4FC"), "Vằn trắng bạc đen, tai hổ và sấm chớp trắng."),
    ("Chu Tước Niết Bàn", E, HOA, "magma", "F43F5E", "BE123C", "FACC15", "9F1239",
     ("head:plume:FACC15:EF4444", "wings:flame:EF4444:FACC15:1", "tails:phoenix:FB7185:FACC15:3"), ("flame", "FB7185", "FACC15"),
     "Mào phượng vàng đỏ, cánh lửa, ba đuôi lông hồng."),
    ("Huyền Vũ Băng Giáp", R, BANG, "frost", "1D4ED8", "1E3A8A", "93C5FD", "172554",
     ("back:shell:1E3A8A:60A5FA", "orbit:ice:BFDBFE:FFFFFF:7"), ("bubble", "93C5FD", "FFFFFF"),
     "Mai rùa huyền thạch, vòng nước xoáy băng."),
    ("Kỳ Lân Sấm Sét", E, LOI, "holo", "60A5FA", "2563EB", "E0E7FF", "1E3A8A",
     ("horns:unicorn:38BDF8:FFFFFF", "tails:comet:93C5FD:C4B5FD:2", "ride:runes:60A5FA:FDE047"), ("bolt", "60A5FA", "FDE047"),
     "Độc giác phát điện lam, vòng điện quanh chân."),
    ("Cửu Vĩ Thiên Hồ", M, QUANG, "gloss", "FFF1F5", "EC4899", "FBCFE8", "BE185D",
     ("ears:fox:FFF1F5:F472B6", "tails:fox:FFFFFF:F472B6:9", "orbit:petals:FBCFE8:F472B6:8"), ("petal", "F9A8D4", "FFFFFF"),
     "Tai cáo hồng phấn và chín chiếc đuôi trắng hồng."),
    ("Kim Sí Điểu Garuda", R, QUANG, "gold", "F59E0B", "92400E", "FEF08A", "78350F",
     ("wings:feather:F59E0B:FDE047:1", "head:plume:FDE047:F59E0B"), ("spark", "FDE047", "F59E0B"),
     "Cánh đại bàng vàng kim, miện chim thần."),
    ("Ứng Long Hỗn Độn", M, AM, "void", "1F1147", "7C3AED", "FACC15", "0B0717",
     ("horns:dragon:FACC15:7C3AED", "wings:dragon:6D28D9:FACC15:1", "tails:dragon:4C1D95:FACC15:1", "pads:spike:0B0717:FACC15"),
     ("flame", "A855F7", "EF4444"), "Giáp hắc kim, cánh rồng tím, đôi mắt đỏ rực."),
    ("Tổ Long Sáng Thế", M, QUANG, "nebula", "312E81", "8B5CF6", "FDE68A", "FACC15",
     ("horns:dragon:FDE68A:FFFFFF", "wings:dragon:8B5CF6:FDE68A:1", "tails:dragon:6366F1:FDE68A:3", "orbit:stars:FFFFFF:FDE68A:10"),
     ("star", "FFFFFF", "C4B5FD"), "Thân rồng tinh vân bán trong suốt, có cả bầu sao bên trong."),
    # --- 4. Mecha Cyber & Công Nghệ Tương Lai ---
    ("Robot Trợ Lý Mini-Bot", C, LOI, "gloss", "F8FAFC", "94A3B8", "E2E8F0", "0EA5E9",
     ("face:led:0B1220:22D3EE", "chest:core:22D3EE"), ("spark", "22D3EE", "FFFFFF"),
     "Vỏ trắng sứ, màn hình đen với đôi mắt LED."),
    ("Cyborg Đặc Nhiệm Neon", C, LOI, "carbon", "94A3B8", "475569", "E2E8F0", "334155",
     ("face:eyepatch:EF4444:1F2937", "pads:plate:64748B:EF4444"), ("spark", "EF4444", "E2E8F0"),
     "Titan bạc, kính hồng ngoại một mắt."),
    ("Chiến Giáp Gundam RX-DTH", E, QUANG, "gloss", "F1F5F9", "2563EB", "FFFFFF", "1D4ED8",
     ("head:crest:FACC15:DC2626", "pads:gundam:FFFFFF:1D4ED8", "wings:mech:F1F5F9:38BDF8:1", "chest:core:22D3EE"),
     ("spark", "38BDF8", "FACC15"), "Ăng-ten chữ V vàng, giáp trắng xanh đỏ, cánh Beam."),
    ("Sát Thủ Cyber Katana", R, AM, "carbon", "0D121D", "F43F5E", "FB7185", "111827",
     ("hand:katana:FB7185:E2E8F0", "face:visor:FB7185"), ("spark", "FB7185", "F43F5E"),
     "Carbon đen, mạch hồng neon sáng theo nhịp thở."),
    ("Pháo Đài Bay Drone-X", R, LOI, "carbon", "334155", "0891B2", "22D3EE", "0F172A",
     ("orbit:rotors:22D3EE:0F172A:4", "chest:core:22D3EE"), ("spark", "22D3EE", "A5F3FC"),
     "Bốn cánh quạt cyan giữ thăng bằng trên không."),
    ("Hộ Vệ Mecha Hoàng Kim", E, QUANG, "gold", "FCD34D", "B45309", "FFFBEB", "713F12",
     ("pads:gundam:FACC15:7C2D12", "chest:reactor:67E8F9:FACC15", "wings:mech:FACC15:67E8F9:1"), ("spark", "67E8F9", "FACC15"),
     "Mạ vàng 24K, lõi Arc Reactor trên ngực."),
    ("Hacker Ma Trận Số", R, LOI, "carbon", "0B1512", "16A34A", "22C55E", "052E16",
     ("head:hood:052E16:22C55E", "orbit:binary:22C55E:86EFAC:8"), ("crumb", "22C55E", "86EFAC"),
     "Thân tối, luồng dữ liệu 01 xanh lục chảy dọc."),
    ("Chiến Cơ Siêu Thanh Valkyrie", E, BANG, "gold", "BAE6FD", "0369A1", "F0F9FF", "0C4A6E",
     ("wings:mech:E0F2FE:38BDF8:2", "face:visor:38BDF8", "tails:comet:38BDF8:FFFFFF:2"), ("flame", "38BDF8", "E0F2FE"),
     "Cánh tiêm kích và luồng plasma lam."),
    ("Chiến Binh Chrome Lỏng", E, BANG, "holo", "CBD5E1", "64748B", "F8FAFC", "475569",
     ("pads:crystal:E2E8F0:94A3B8", "orbit:orbs:F1F5F9:94A3B8:6"), ("bubble", "F1F5F9", "94A3B8"),
     "Bạc gương lỏng phản chiếu mọi thứ quanh mình."),
    ("Thần Máy Omega Deus", M, LOI, "carbon", "1E293B", "2563EB", "FACC15", "0B1220",
     ("wings:energy:60A5FA:FACC15:4", "head:crest:FACC15:60A5FA", "chest:reactor:FACC15:60A5FA", "back:gears:FACC15:60A5FA"),
     ("bolt", "60A5FA", "FACC15"), "Tám thanh cánh lượng tử, hồ quang vàng lam."),
    # --- 5. Tiên Hiệp & Thần Thoại Phương Đông ---
    ("Tiểu Đạo Đồng Luyện Đan", C, HOA, "gloss", "FDE68A", "D97706", "FFFBEB", "78350F",
     ("head:taoist:1F2937:FACC15", "hand:gourd:DC2626:FACC15", "orbit:papers:FDE047:DC2626:3"), ("spark", "FDE047", "DC2626"),
     "Mũ đạo sĩ, hồ lô đỏ và những lá bùa vàng."),
    ("Thanh Vân Kiếm Khách", C, BANG, "gloss", "BAE6FD", "0284C7", "F0F9FF", "155E75",
     ("head:hairpin:6EE7B7:F0FDFA", "cape:silk:BAE6FD:E0F2FE", "back:swords:7DD3FC:FFFFFF:3"), ("spark", "BAE6FD", "FFFFFF"),
     "Trâm ngọc, áo lụa xanh nhạt và ba thanh kiếm nhỏ."),
    ("Ngự Kiếm Phi Tiên", E, BANG, "frost", "7DD3FC", "0369A1", "FFFFFF", "0C4A6E",
     ("ride:sword:38BDF8:E0F2FE", "cape:silk:FFFFFF:BAE6FD", "head:hairpin:38BDF8:FFFFFF"), ("petal", "FFFFFF", "7DD3FC"),
     "Đứng trên phi kiếm lam ngọc, dải lụa trắng tung bay."),
    ("Đan Đạo Tông Sư", R, HOA, "gold", "D97706", "92400E", "FDE68A", "581C87",
     ("hand:cauldron:FACC15:A855F7", "orbit:smoke:A855F7:E9D5FF:3", "head:taoist:581C87:FACC15"), ("bubble", "A855F7", "FACC15"),
     "Đỉnh luyện đan vàng tỏa khói tím."),
    ("Đấu Chiến Đại Thánh", M, HOA, "gold", "F59E0B", "B45309", "FEF3C7", "991B1B",
     ("head:circlet:FACC15:DC2626", "ride:cloud:FEF3C7:FACC15", "pads:plate:FACC15:DC2626", "cape:royal:DC2626:FACC15"),
     ("star", "FACC15", "DC2626"), "Kim cô, giáp hoàng kim, hai lông trĩ và Cân Đẩu Vân."),
    ("Na Tra Tam Thái Tử", E, HOA, "magma", "FB7185", "E11D48", "FDE047", "881337",
     ("cape:silk:DC2626:F87171", "ride:wheels:F97316:FDE047", "hand:fists:FACC15:DC2626:1"), ("flame", "F97316", "DC2626"),
     "Hỗn Thiên Lăng đỏ và đôi Phong Hỏa Luân."),
    ("Nguyệt Cung Tiên Tử", R, BANG, "frost", "E0E7FF", "818CF8", "FFFFFF", "4338CA",
     ("back:moon:F1F5F9:C7D2FE", "cape:silk:E0E7FF:FBCFE8", "orbit:stars:FFFFFF:C7D2FE:7"), ("star", "FFFFFF", "C7D2FE"),
     "Trăng khuyết bạc sau đầu, bụi sao rơi nhẹ."),
    ("Âm Dương Sư Huyền Bí", R, AM, "carbon", "1F2937", "6D28D9", "F8FAFC", "111827",
     ("head:onmyoji:0F172A:FACC15", "orbit:papers:F8FAFC:DC2626:5"), ("spark", "F8FAFC", "A78BFA"),
     "Mũ Onmyoji đen vàng, năm hình nhân giấy hộ thân."),
    ("Phật Quang Kim Thân", E, QUANG, "gold", "EAB308", "A16207", "FEF9C3", "854D0E",
     ("back:nimbus:FDE047:FFFFFF", "chest:beads:7C2D12:FACC15", "ride:runes:FACC15:FFFFFF"), ("spark", "FDE047", "FFFFFF"),
     "Kim thân đồng vàng, chuỗi hạt bồ đề, vòng kim quang."),
    ("Vạn Cổ Kiếm Đế", M, QUANG, "holo", "F8FAFC", "A16207", "FDE68A", "1E3A8A",
     ("back:swords:FACC15:60A5FA:9", "cape:royal:F8FAFC:FACC15", "head:hairpin:FACC15:FFFFFF"), ("spark", "FACC15", "60A5FA"),
     "Kiếm luân chín thần kiếm ngũ sắc xoay không ngừng."),
    # --- 6. Ma Giới & Bóng Đêm ---
    ("Tiểu Ác Ma Tinh Nghịch", C, AM, "gloss", "A855F7", "7E22CE", "E9D5FF", "3B0764",
     ("horns:demon:7E22CE:F0ABFC", "wings:bat:581C87:A855F7:1"), ("heart", "A855F7", "F0ABFC"),
     "Sừng cong tím, cánh dơi mini và nụ cười lém lỉnh."),
    ("Bá Tước Ma Cà Rồng", R, AM, "gloss", "CBD5E1", "9F1239", "F1F5F9", "0F172A",
     ("cape:vampire:0B0B12:B91C1C", "chest:tie:B91C1C:FACC15", "orbit:smoke:DC2626:450A0A:2"), ("spark", "DC2626", "7F1D1D"),
     "Áo choàng đen lót đỏ cổ cao, mắt ruby và sương đỏ."),
    ("Tử Thần Thuần Hồn", E, AM, "void", "111827", "0D9488", "2DD4BF", "030712",
     ("head:hood:030712:2DD4BF", "orbit:orbs:2DD4BF:5EEAD4:5", "cape:cloud:111827:2DD4BF"), ("flame", "2DD4BF", "5EEAD4"),
     "Mũ trùm sâu thẳm, đôi mắt lửa xanh lục lam."),
    ("Kỵ Sĩ Địa Ngục Hắc Diệm", R, HOA, "magma", "18181B", "DC2626", "A21CAF", "09090B",
     ("head:helmet:18181B:DC2626", "pads:spike:18181B:DC2626"), ("flame", "DC2626", "A21CAF"),
     "Giáp sắt đen, vết nứt cháy lửa đỏ tím."),
    ("Pháp Sư Băng Cốt Lich", E, BANG, "frost", "64748B", "0284C7", "A5F3FC", "0F172A",
     ("head:icecrown:0F172A:67E8F9", "orbit:orbs:67E8F9:FFFFFF:2", "pads:crystal:67E8F9:0F172A"), ("flame", "67E8F9", "FFFFFF"),
     "Vương miện băng đen, hai cầu lửa băng trên vai."),
    ("Bóng Ma Ảo Ảnh", C, AM, "frost", "EDE9FE", "8B5CF6", "FFFFFF", "6D28D9",
     ("tails:comet:DDD6FE:FFFFFF:1", "orbit:smoke:DDD6FE:FFFFFF:2"), ("bubble", "DDD6FE", "FFFFFF"),
     "Nửa trong suốt, lúc tỏ lúc mờ."),
    ("Độc Vương Hắc Tinh", R, AM, "nebula", "4C1D95", "65A30D", "A3E635", "2E1065",
     ("pads:crystal:A855F7:A3E635", "orbit:fireflies:A3E635:C084FC:9"), ("bubble", "A3E635", "C084FC"),
     "Pha lê tím lục mọc trên vai, bào tử sáng lơ lửng."),
    ("Huyết Nguyệt Ma Tôn", E, AM, "void", "450A0A", "DC2626", "F87171", "0C0A09",
     ("back:moon:DC2626:7F1D1D", "horns:demon:0C0A09:DC2626", "orbit:smoke:7F1D1D:0C0A09:3"), ("spark", "EF4444", "7F1D1D"),
     "Mặt trăng máu sau lưng, hào quang hắc sát."),
    ("Chúa Tể Vực Thẳm Abyss", M, AM, "void", "0B0716", "7C3AED", "C084FC", "030108",
     ("horns:demon:1E1033:C084FC", "wings:bat:1E1033:9333EA:2", "back:ring:A855F7:581C87", "chest:core:A855F7"),
     ("flame", "A855F7", "581C87"), "Lõi bóng đêm, ký hiệu ma đạo tím xoay quanh."),
    ("Ma Thần Hủy Diệt Ragnarok", M, HOA, "magma", "1C0A05", "EA580C", "FACC15", "0C0502",
     ("horns:demon:0C0502:F97316", "wings:dragon:1C0A05:F59E0B:2", "pads:spike:0C0502:F97316", "orbit:rocks:44403C:F97316:6"),
     ("flame", "F97316", "FACC15"), "Bốn cánh ma vương viền lửa vàng, đại giác ngút trời."),
    # --- 7. Vũ Trụ & Thiên Hà ---
    ("Phi Hành Gia Apollo", C, QUANG, "gloss", "FFFFFF", "94A3B8", "E2E8F0", "F97316",
     ("head:astro:FACC15:FFFFFF", "back:backpack:F1F5F9:F97316"), ("star", "FFFFFF", "FACC15"),
     "Mũ vòm kính phản chiếu vàng, ba lô trắng."),
    ("Tinh Linh Sao Băng", C, BANG, "gloss", "22D3EE", "0E7490", "CFFAFE", "164E63",
     ("tails:comet:67E8F9:FFFFFF:3", "orbit:sparks:CFFAFE:67E8F9:6"), ("star", "67E8F9", "FFFFFF"),
     "Xanh ngọc lam, kéo theo vệt bụi sao."),
    ("Sứ Giả Bắc Cực Quang", R, BANG, "holo", "A7F3D0", "10B981", "F0ABFC", "065F46",
     ("back:aurora:34D399:F0ABFC", "orbit:stars:FFFFFF:A7F3D0:6"), ("spark", "34D399", "F0ABFC"),
     "Dải cực quang lục, hồng, tím uốn lượn sau lưng."),
    ("Hộ Vệ Hoàng Đạo", R, QUANG, "gold", "FDE68A", "A16207", "FFFBEB", "1E3A8A",
     ("back:zodiac:FACC15:93C5FD", "orbit:stars:FDE68A:FFFFFF:12"), ("star", "FDE68A", "93C5FD"),
     "Hai vòng kim loại chéo khắc mười hai chòm sao."),
    ("Thực Thể Tinh Vân Nebula", E, AM, "nebula", "6D28D9", "DB2777", "38BDF8", "1E1B4B",
     ("orbit:stars:FFFFFF:F0ABFC:12", "wings:butterfly:C026D3:38BDF8:1"), ("star", "F0ABFC", "38BDF8"),
     "Mây tím hồng lam với hàng nghìn ngôi sao nhỏ."),
    ("Lữ Khách Thời Gian", E, QUANG, "gold", "FCD34D", "B45309", "FEF3C7", "422006",
     ("back:gears:FACC15:B45309:3", "face:glasses:B45309:FEF3C7", "orbit:sand:FDE68A:FACC15:6"), ("spark", "FACC15", "FDE68A"),
     "Ba bánh răng vàng quay ngược dòng thời gian."),
    ("Tinh Thể Lượng Tử Tesseract", E, LOI, "frost", "A5B4FC", "4F46E5", "E0E7FF", "312E81",
     ("back:tesseract:818CF8:E0E7FF", "orbit:bolts:A5B4FC:FFFFFF:6", "pads:crystal:A5B4FC:FFFFFF"), ("bolt", "A5B4FC", "FFFFFF"),
     "Pha lê đa diện, sét phóng ra từ khối tesseract."),
    ("Thần Mặt Trời Helios", E, HOA, "magma", "FBBF24", "EA580C", "FEF08A", "9A3412",
     ("back:sun:FDE047:F97316", "head:crown:FDE047:F97316"), ("flame", "FDE047", "F97316"),
     "Thái dương rực rỡ với nhật hoa bùng cháy."),
    ("Chúa Tể Hố Đen Singularity", M, AM, "void", "030303", "F97316", "FFF7ED", "0A0A0A",
     ("back:eclipse:F97316:FFF7ED", "orbit:sparks:FDBA74:FFFFFF:10", "face:visor:FFF7ED"), ("spark", "F97316", "FFF7ED"),
     "Tâm đen tuyệt đối, đĩa bồi tụ cam trắng quanh mình."),
    ("Đấng Kiến Tạo Chiều Thứ 4", M, QUANG, "holo", "F1F5F9", "94A3B8", "FACC15", "334155",
     ("back:tesseract:FACC15:38BDF8:2", "back:ring:E2E8F0:FACC15", "wings:energy:FFFFFF:FACC15:2"), ("spark", "FFFFFF", "38BDF8"),
     "Bạch kim, hai khối tesseract đồng tâm ngược sắc."),
    # --- 8. Nguyên Tố & Thần Linh Tự Nhiên ---
    ("Tinh Linh Giọt Nước", C, BANG, "frost", "38BDF8", "0284C7", "E0F2FE", "075985",
     ("orbit:bubbles:BAE6FD:FFFFFF:9",), ("bubble", "BAE6FD", "FFFFFF"),
     "Ngọc nước biển trong veo, bong bóng quanh mình."),
    ("Băng Hoàng Vĩnh Cửu", E, BANG, "frost", "E0F2FE", "38BDF8", "FFFFFF", "0369A1",
     ("head:icecrown:BAE6FD:FFFFFF", "pads:crystal:7DD3FC:FFFFFF", "orbit:snow:FFFFFF:BAE6FD:10"), ("star", "FFFFFF", "BAE6FD"),
     "Vương miện băng, gai băng trên vai, bông tuyết không tan."),
    ("Hỏa Thần Dung Nham", R, HOA, "magma", "292524", "F97316", "FB923C", "1C1917",
     ("pads:spike:292524:F97316", "orbit:rocks:44403C:FB923C:5"), ("flame", "F97316", "FDBA74"),
     "Đá đen nứt nẻ, nham thạch cam chảy bên trong."),
    ("Lôi Thần Raijin", E, LOI, "carbon", "1E3A8A", "2563EB", "BFDBFE", "0F172A",
     ("back:drums:FACC15:DC2626:7", "horns:demon:FACC15:FFFFFF", "orbit:bolts:BFDBFE:FFFFFF:6"), ("bolt", "BFDBFE", "FFFFFF"),
     "Vòng trống sấm sau lưng, chớp xanh trắng nổ vang."),
    ("Phong Thần Bão Táp", R, BANG, "gloss", "34D399", "059669", "D1FAE5", "064E3B",
     ("ride:vortex:6EE7B7:D1FAE5", "cape:scarf:10B981:D1FAE5"), ("petal", "6EE7B7", "FFFFFF"),
     "Lốc ngọc lục bảo nâng LUMI khỏi mặt đất."),
    ("Nham Vương Đại Địa", R, QUANG, "gloss", "B45309", "78350F", "FCD34D", "451A03",
     ("orbit:rocks:92400E:FCD34D:7", "pads:crystal:FCD34D:92400E"), ("crumb", "FCD34D", "92400E"),
     "Thạch anh vàng, những tảng đá hộ vệ bay quanh."),
    ("Mộc Linh Rừng Cổ Thụ", C, BANG, "gloss", "84CC16", "4D7C0F", "D9F99D", "365314",
     ("horns:branch:78350F:BEF264", "orbit:fireflies:FDE047:BEF264:9"), ("petal", "BEF264", "FDE047"),
     "Sừng là nhánh cây lá phát sáng, đom đóm vây quanh."),
    ("Sa Mạc Pharaoh", E, QUANG, "gold", "FBBF24", "A16207", "FEF3C7", "1D4ED8",
     ("head:pharaoh:FACC15:1D4ED8", "orbit:sand:FCD34D:FDE68A:9", "chest:beads:1D4ED8:FACC15"), ("crumb", "FCD34D", "FDE68A"),
     "Mũ sọc vàng xanh lam, lốc cát vàng quấn quanh."),
    ("Hải Vương Poseidon", E, BANG, "holo", "0EA5E9", "075985", "99F6E4", "0C4A6E",
     ("head:trident:FACC15:67E8F9", "ride:vortex:38BDF8:CFFAFE", "pads:plate:0891B2:FACC15"), ("bubble", "67E8F9", "FFFFFF"),
     "Vương miện tam xoa, vảy ngọc trai xanh, sóng cuộn dưới chân."),
    ("Thần Nguyên Tố Tối Thượng", M, QUANG, "holo", "F8FAFC", "8B5CF6", "FACC15", "334155",
     ("orbit:gems:EF4444:38BDF8:5", "back:ring:FACC15:38BDF8", "wings:crystal:FDE68A:67E8F9:2", "head:crown:FFFFFF:EF4444"),
     ("star", "FACC15", "67E8F9"), "Năm viên ngọc ngũ hành, thân chuyển sắc theo chu kỳ."),
    # --- 9. Anime, Idol & Trendy ---
    ("Bánh Dày Sakura Mochi", C, QUANG, "gloss", "FBCFE8", "EC4899", "FFF1F5", "9D174D",
     ("orbit:petals:F9A8D4:FFFFFF:8", "head:laurel:4ADE80:F9A8D4"), ("petal", "F9A8D4", "FFFFFF"),
     "Hồng sữa mềm mịn, lá anh đào trên đầu."),
    ("Idol TikTok Triệu View", R, LOI, "holo", "111827", "FE2C55", "25F4EE", "FE2C55",
     ("face:stars:FE2C55:25F4EE", "hand:mic:FACC15:111827", "orbit:hearts:FE2C55:25F4EE:7"), ("heart", "FE2C55", "25F4EE"),
     "Kính sao hai màu, micro vàng và cơn mưa tim."),
    ("DJ Bàn Xoay EDM", R, LOI, "carbon", "7C3AED", "DB2777", "F0ABFC", "22D3EE",
     ("hand:equalizer:22D3EE:F472B6", "face:visor:F472B6"), ("note", "22D3EE", "F472B6"),
     "Tai nghe cột sóng Equalizer nhảy theo nhạc."),
    ("Streamer Tai Mèo RGB", E, LOI, "carbon", "1E1B4B", "7C3AED", "F472B6", "0F172A",
     ("ears:cat:F472B6:22D3EE", "hand:equalizer:F472B6:22D3EE", "back:ring:22D3EE:F472B6"), ("heart", "F472B6", "22D3EE"),
     "Tai mèo RGB, đèn vòng livestream sau lưng."),
    ("Siêu Đầu Bếp Hoàng Gia", C, HOA, "gloss", "FFF7ED", "FB923C", "FDE68A", "B91C1C",
     ("head:chef:FFFFFF:F1F5F9", "cape:scarf:DC2626:991B1B", "hand:ladle:FACC15:FDE68A"), ("spark", "FACC15", "FB923C"),
     "Mũ đầu bếp trắng, khăn đỏ và chiếc muôi vàng."),
    ("Thám Tử Lừng Danh", C, QUANG, "gloss", "D6A36B", "92400E", "FEF3C7", "451A03",
     ("head:detective:78350F:D6A36B", "chest:tie:DC2626:FFFFFF", "hand:magnifier:FACC15:BAE6FD"), ("star", "FACC15", "FFFFFF"),
     "Mũ nâu, nơ đỏ và chiếc kính lúp không bỏ sót gì."),
    ("Học Viện Phép Thuật Chibi", R, HOA, "gloss", "B45309", "7C2D12", "FCD34D", "7F1D1D",
     ("cape:scarf:991B1B:FACC15", "face:round:1F2937:FEF3C7", "hand:wand:78350F:FDE047"), ("spark", "FDE047", "F97316"),
     "Khăn đỏ vàng, kính tròn, đũa phép sáng đầu."),
    ("Hoàng Tử Trà Sữa Trân Châu", R, BANG, "gloss", "E7C9A9", "A16207", "FFF7ED", "6B4423",
     ("orbit:pearls:2B1A12:6B4423:8", "hand:teacup:FDE8D0:6B4423", "head:crown:FACC15:E7C9A9"), ("bubble", "E7C9A9", "6B4423"),
     "Kem trà sữa thơm béo, trân châu đen bay như vệ tinh."),
    ("Thuyền Trưởng Hải Tặc", R, HOA, "gloss", "F97316", "9A3412", "FED7AA", "1F2937",
     ("head:pirate:111827:FACC15", "face:eyepatch:111827:FACC15", "hand:compass:FACC15:DC2626"), ("star", "FACC15", "DC2626"),
     "Mũ ba góc viền vàng, la bàn chỉ về kho báu."),
    ("Siêu Sao Sân Cỏ Vô Địch", E, QUANG, "gold", "22C55E", "15803D", "FDE047", "FFFFFF",
     ("head:headband:FFFFFF:DC2626", "hand:trophy:FACC15:FEF08A", "orbit:orbs:FFFFFF:22C55E:1"), ("star", "FDE047", "FFFFFF"),
     "Băng trán, cúp vàng mini và quả cầu sáng quanh chân."),
    # --- 10. Chí Tôn Tối Thượng ---
    ("Thiên Sứ Sáu Cánh Seraphim", M, QUANG, "holo", "FFFBEB", "D97706", "FFFFFF", "CA8A04",
     ("wings:feather:FFFFFF:FACC15:3", "back:nimbus:FDE047:FFFFFF", "head:laurel:FACC15:FFFFFF"), ("star", "FFFFFF", "FACC15"),
     "Sáu cánh trắng vàng mở ra như bình minh."),
    ("Chiến Thần Bắc Âu Odin", M, LOI, "gold", "94A3B8", "1D4ED8", "E2E8F0", "1E293B",
     ("head:winged:FACC15:E2E8F0", "face:eyepatch:1E293B:FACC15", "cape:royal:1E3A8A:FACC15", "orbit:orbs:60A5FA:FACC15:2"),
     ("bolt", "60A5FA", "FACC15"), "Mũ giáp cánh vàng, băng mắt và hai luồng sáng thông thái."),
    ("Đế Vương Thần Sét Zeus", M, LOI, "holo", "DBEAFE", "2563EB", "FFFFFF", "1E40AF",
     ("cape:cloud:E2E8F0:93C5FD", "head:thunder:FDE047:FFFFFF", "orbit:bolts:FDE047:93C5FD:9", "ride:cloud:E2E8F0:93C5FD"),
     ("bolt", "FDE047", "93C5FD"), "Áo choàng mây bạc, vương miện sấm sét."),
    ("Nữ Thần Chiến Thắng Nike", M, QUANG, "gold", "FEF3C7", "CA8A04", "FFFFFF", "A16207",
     ("head:laurel:FACC15:FEF08A", "wings:feather:FEF3C7:FACC15:2", "orbit:sparks:FACC15:FFFFFF:10"), ("spark", "FACC15", "FFFFFF"),
     "Vòng nguyệt quế vàng, cánh khải hoàn rắc bụi vàng."),
    ("Phượng Hoàng Băng Lửa Song Sinh", M, HOA, "magma", "F43F5E", "38BDF8", "7DD3FC", "7C2D12",
     ("wings:flame:F43F5E:38BDF8:2", "tails:phoenix:F43F5E:38BDF8:5", "head:plume:FDE047:38BDF8"), ("flame", "F43F5E", "38BDF8"),
     "Nửa lửa hồng ngọc, nửa băng lam, hòa làm một."),
    ("Cự Thần Thiên Hà Galactus", M, AM, "nebula", "4C1D95", "DB2777", "A78BFA", "3B0764",
     ("head:cosmic:7C3AED:F0ABFC", "orbit:planets:F97316:38BDF8:3", "pads:gundam:4C1D95:F0ABFC", "back:ring:F0ABFC:7C3AED"),
     ("star", "F0ABFC", "A78BFA"), "Mũ trụ vũ trụ, ba hành tinh có vành đai quay quanh."),
    ("Thần Thời Gian Chronos", M, QUANG, "gold", "FDE68A", "92400E", "FFFFFF", "1E293B",
     ("back:armillary:FACC15:FDE68A", "back:clock:FACC15:1E293B", "orbit:sand:FDE68A:FACC15:8", "head:crown:FACC15:38BDF8"),
     ("spark", "FACC15", "FFFFFF"), "Thiên cầu Armillary vàng xoay trên nhiều trục."),
    ("Hỗn Độn Thái Cực Chí Tôn", M, AM, "void", "0A0A0A", "E5E7EB", "FFFFFF", "171717",
     ("orbit:koi:FFFFFF:0A0A0A:2", "back:ring:FFFFFF:52525B", "cape:cloud:27272A:F4F4F5", "ride:runes:FFFFFF:71717A"),
     ("spark", "FFFFFF", "71717A"), "Hai linh ngư Âm Dương bơi quanh giữa hư không."),
    ("Độc Cô Kiếm Thần Hoàng Kim", M, QUANG, "gold", "F8FAFC", "B45309", "FACC15", "78350F",
     ("back:swords:FACC15:FFFFFF:7", "ride:sword:FACC15:FFFFFF", "cape:silk:FFFFFF:FACC15", "back:nimbus:FACC15"),
     ("spark", "FACC15", "FFFFFF"), "Bạch kim ánh vàng, mỗi nhịp thở là một làn kiếm khí."),
    ("Sáng Thế Thần LUMI-OMEGA", M, QUANG, "holo", "FFE9A8", "F59E0B", "F0ABFC", "4F46E5",
     ("wings:energy:FFFFFF:FACC15:6", "head:crown:FACC15:F0ABFC", "back:tesseract:FACC15:F0ABFC:2", "back:nimbus:FFFFFF",
      "orbit:gems:F0ABFC:67E8F9:10"), ("star", "FACC15", "F0ABFC"),
     "Tinh thể cầu vồng hoàng kim, mười hai cánh năng lượng 4D, vương miện Đế Vương DTHub."),
), start=1))

BY_CODE = {skin.code: skin for skin in SKIN_REGISTRY}
BY_RARITY = {rarity: tuple(skin for skin in SKIN_REGISTRY if skin.rarity == rarity) for rarity in (C, R, E, M)}


def of_set(number: int) -> tuple:
    return tuple(skin for skin in SKIN_REGISTRY if skin.set_no == number)
