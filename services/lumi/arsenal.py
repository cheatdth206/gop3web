"""Weapons, mounts, gems, skills and talents: the data behind ``services.lumi.hero`` and ``combat``.

Every weapon system fights in its own way (``hits``, ``pierce``, ``life`` ...). The three weapons of a system share
that way and differ in rarity, element and look. Numbers are percent unless a name says otherwise.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class System:
    code: str
    name: str
    text: str
    ultimate: str
    ult_text: str
    atk: int       # share of the weapon's strength that goes to attack, health and defence
    hp: int
    guard: int
    speed: int     # attacks per 100 seconds of an average fighter = 100
    hits: tuple    # share of attack for each hit of a normal attack
    ult_hits: tuple
    crit: int = 0
    pierce: int = 0     # defence ignored
    life: int = 0       # share of the damage that heals
    slow: int = 0       # the enemy's attacks come later, for two seconds
    shield: int = 0     # share of attack turned into a shield
    reflect: int = 0


SYSTEMS = {system.code: system for system in (
    System("blade", "Kiếm Quang", "Chém chữ X đơn mục tiêu, xuyên 30% giáp.", "Vạn Kiếm Quy Tông",
           "24 thanh quang kiếm từ trời giáng xuống.", 99, 90, 90, 105, (56, 56), (19,) * 24, pierce=30),
    System("cannon", "Pháo Cyber", "Hai nòng bắn laser xuyên phá, bỏ qua khiên.", "Pháo Kích Quỹ Đạo 24/7",
           "Vệ tinh DTHub khóa mục tiêu và bắn cột sáng.", 122, 85, 80, 92, (62, 62), (120, 120, 150), pierce=15),
    System("reaper", "Lưỡi Hái & Chiến Thương", "Quét 360 độ, hút máu theo sát thương.", "Trảm Không Gian 4D",
           "Nhát chém chuẩn theo phần trăm máu tối đa.", 104, 105, 85, 88, (118,), (160,), life=10),
    System("staff", "Pháp Trượng 4D", "Ba cầu năng lượng làm chậm kẻ địch.", "Lỗ Đen Singularity",
           "Hố đen hút và nghiền ép mục tiêu, gây choáng.", 101, 92, 82, 96, (38, 38, 38), (45,) * 8, slow=18),
    System("bow", "Cung Tinh Tú", "Mưa tên chẻ ba, tỷ lệ chí mạng cao.", "Mưa Tên Phượng Hoàng",
           "Bốn giây mưa tên lửa phủ kín sân đấu.", 113, 82, 78, 118, (33, 33, 33), (28,) * 14, crit=14),
    System("aegis", "Khiên Pháp Bảo", "Đập khiên, hấp thụ và phản sát thương.", "Lĩnh Vực Bất Tử",
           "Mái vòm miễn nhiễm 5 giây và hồi máu.", 76, 112, 120, 90, (84,), (70, 90), shield=14, reflect=10),
)}


@dataclass(frozen=True)
class Weapon:
    code: str
    name: str
    system: str
    rarity: str
    element: str
    colors: tuple   # main, second, glow
    text: str


WEAPONS = {weapon.code: weapon for weapon in (
    Weapon("blade_locket", "Thánh Kiếm Locket", "blade", "rare", "light", ("FAC10A", "F0315F", "FFF3BF"),
           "Thanh kiếm đầu tiên của mọi LUMI, chuôi gắn mặt dây Locket."),
    Weapon("blade_azure", "Thanh Vân Phi Kiếm", "blade", "epic", "ice", ("7DD3FC", "0EA5E9", "E0F2FE"),
           "Phi kiếm mây xanh, lướt theo ý chủ."),
    Weapon("blade_blood", "Huyết Kiếm Ma Tôn", "blade", "mythic", "dark", ("DC2626", "450A0A", "F87171"),
           "Kiếm máu của Ma Tôn, càng đánh càng sắc."),
    Weapon("cannon_vietqr", "Pháo Từ Trường VietQR", "cannon", "rare", "thunder", ("14B8A6", "4F46E5", "5EEAD4"),
           "Hai nòng quét mã, bắn chùm tia từ trường."),
    Weapon("cannon_railgun", "Đại Bác Railgun 206", "cannon", "epic", "thunder", ("6366F1", "1E1B4B", "A5B4FC"),
           "Ray điện từ gia tốc tới tốc độ 206."),
    Weapon("cannon_omega", "Hỏa Pháo Omega", "cannon", "mythic", "fire", ("F97316", "1C1917", "FDE047"),
           "Lõi mặt trời thu nhỏ trong nòng pháo."),
    Weapon("reaper_spear", "Long Đảm Ngân Thương", "reaper", "rare", "ice", ("E2E8F0", "0EA5E9", "F8FAFC"),
           "Ngọn thương bạc của người không biết sợ."),
    Weapon("reaper_death", "Lưỡi Hái Tử Thần", "reaper", "epic", "dark", ("7C3AED", "111827", "C4B5FD"),
           "Lưỡi cong gặt sạch bóng tối."),
    Weapon("reaper_dragon", "Chiến Kích Hỏa Long", "reaper", "mythic", "fire", ("DC2626", "FACC15", "FB923C"),
           "Kích rồng lửa, mỗi vòng quét là một cơn bão."),
    Weapon("staff_tesseract", "Quyền Trượng Tesseract", "staff", "rare", "light", ("4F46E5", "FAC10A", "A5B4FC"),
           "Khối 4D trên đỉnh trượng xoay không ngừng."),
    Weapon("staff_nebula", "Trượng Tinh Vân", "staff", "epic", "dark", ("A21CAF", "1E1B4B", "F0ABFC"),
           "Cất cả một tinh vân trong viên ngọc."),
    Weapon("staff_yinyang", "Pháp Luân Âm Dương", "staff", "mythic", "light", ("F8FAFC", "0F172A", "FACC15"),
           "Hai nửa Âm Dương quay quanh nhau vĩnh viễn."),
    Weapon("bow_frost", "Nỏ Băng Vĩnh Cửu", "bow", "rare", "ice", ("38BDF8", "E0F2FE", "BAE6FD"),
           "Mũi tên băng không bao giờ tan."),
    Weapon("bow_thunder", "Cung Sấm Sét", "bow", "epic", "thunder", ("FACC15", "3730A3", "FEF08A"),
           "Dây cung là một tia chớp."),
    Weapon("bow_phoenix", "Cung Phượng Hoàng Lửa", "bow", "mythic", "fire", ("EF4444", "FACC15", "FDBA74"),
           "Mỗi mũi tên là một chiếc lông phượng."),
    Weapon("aegis_bento", "Khiên Bất Diệt Bento", "aegis", "rare", "light", ("4F46E5", "FAC10A", "C7D2FE"),
           "Hộp Bento đóng nắp thì không gì mở được."),
    Weapon("aegis_seal", "Ấn Rồng Hoàng Kim", "aegis", "epic", "fire", ("FACC15", "B91C1C", "FEF3C7"),
           "Ấn vàng khắc rồng, đóng xuống là lệnh."),
    Weapon("aegis_bagua", "Gương Bát Quái", "aegis", "mythic", "dark", ("14B8A6", "7C2D12", "FDE68A"),
           "Tám quẻ phản lại mọi đòn đánh."),
)}
STARTER = "blade_locket"


@dataclass(frozen=True)
class Mount:
    code: str
    name: str
    rarity: str
    colors: tuple
    speed: int
    power: int  # percent on attack, health and defence
    text: str


MOUNTS = {mount.code: mount for mount in (
    Mount("mount_cloud", "Cân Đẩu Vân", "rare", ("FEF3C7", "FACC15"), 8, 3, "Đám mây vàng bay theo ý nghĩ."),
    Mount("mount_board", "Ván Trượt Cyber", "rare", ("111827", "22D3EE"), 10, 2, "Ván trượt phản lực đèn neon."),
    Mount("mount_saucer", "Đĩa Bay Lượng Tử", "epic", ("CBD5E1", "A855F7"), 12, 6, "Đĩa bay ba đèn, lúc ẩn lúc hiện."),
    Mount("mount_dragon", "Rồng Lửa Hộ Đế", "mythic", ("DC2626", "FACC15"), 16, 10, "Rồng lửa cuộn mình nâng LUMI."),
    Mount("mount_throne", "Ngai Vàng Hoàng Kim", "mythic", ("FACC15", "7E22CE"), 9, 14, "Ngai vàng lơ lửng của bậc đế vương."),
)}

# --- Gems --------------------------------------------------------------------------------------------------

GEMS = {  # code: name, stat, value at levels 1-5, colour
    "gem_atk": ("Hồng Ngọc", "atk", (2, 4, 7, 11, 16), "EF4444"),
    "gem_hp": ("Lục Bảo", "hp", (3, 6, 10, 15, 22), "22C55E"),
    "gem_def": ("Hoàng Ngọc", "def", (3, 6, 10, 15, 22), "FACC15"),
    "gem_crit": ("Tử Tinh", "crit", (1, 2, 4, 6, 9), "A855F7"),
    "gem_speed": ("Lam Ngọc", "spd", (1, 2, 3, 5, 7), "38BDF8"),
}
GEM_LEVELS = 5
GEM_MERGE = 3
SOCKETS = ((0, 1), (7, 2), (12, 3))  # weapon level -> open sockets


def gem_of(code: str) -> tuple[str, int] | None:
    base, _, level = str(code).rpartition("_")
    return (base, int(level)) if base in GEMS and level in {"1", "2", "3", "4", "5"} else None


def sockets_of(level: int) -> int:
    return next(count for start, count in reversed(SOCKETS) if level >= start)


# --- Skills and talents ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Skill:
    code: str
    name: str
    level: int      # pet level that unlocks it
    cooldown: int   # seconds
    text: str
    hits: tuple = ()
    effect: dict = field(default_factory=dict)


SKILLS = {skill.code: skill for skill in (
    Skill("comet", "Sao Chổi Giáng Thế", 1, 8, "Gọi sao chổi rơi, gây 210% công.", (70, 140)),
    Skill("milk", "Sữa Sao Hồi Phục", 1, 12, "Hồi 12% máu tối đa.", effect={"heal": 12}),
    Skill("barrier", "Khiên Bento", 5, 11, "Khiên bằng 13% máu tối đa.", effect={"shield": 13}),
    Skill("shock", "Sấm VietQR", 8, 10, "130% công và choáng 1 giây.", (65, 65), {"stun": 1000}),
    Skill("fury", "Cuồng Nộ Hot", 10, 13, "Tăng 30% công trong 5 giây.", effect={"rage": 12, "atk": (30, 5000)}),
    Skill("freeze", "Băng Phong", 12, 10, "120% công, làm chậm 35% trong 3 giây.", (120,), {"slow": (35, 3000)}),
    Skill("drain", "Hút Tinh Hoa", 16, 11, "150% công, hồi 60% sát thương gây ra.", (50, 50, 50), {"life": 60}),
    Skill("breaker", "Ấn Phá Giáp", 20, 12, "100% công, giảm 35% thủ trong 5 giây.", (100,), {"def": (35, 5000)}),
)}
SLOT_STAGES = (1, 2, 3)  # evolution tier that opens skill slot 1, 2, 3

TALENTS = {  # code: name, text, percent per level, levels, talent points spent before it opens
    "power": ("Sức Mạnh", "Công +{}%", 2, 10, 0),
    "vigor": ("Sinh Lực", "Máu +{}%", 2, 10, 0),
    "guard": ("Thiết Giáp", "Thủ +{}%", 2, 10, 0),
    "crit": ("Chí Mạng", "Chí mạng +{}%", 1, 10, 5),
    "life": ("Hút Máu", "Hút {}% sát thương", 1, 10, 5),
    "reflect": ("Phản Đòn", "Phản {}% sát thương nhận", 2, 10, 10),
    "rage": ("Nộ Khí", "Nộ đầy nhanh hơn {}%", 5, 5, 10),
    "immortal": ("Bất Tử", "Khi gần gục, bất tử 3 giây (mỗi trận một lần)", 1, 1, 20),
}

# --- Rarity --------------------------------------------------------------------------------------------------

RANKS = ("common", "rare", "epic", "mythic")
RANK_COLORS = {"common": "94A3B8", "rare": "38BDF8", "epic": "A855F7", "mythic": "F59E0B"}
SKIN_POWER = {"common": 4, "rare": 8, "epic": 13, "legendary": 16, "mythic": 20}   # percent on every stat
WEAPON_POWER = {"rare": 30, "epic": 52, "mythic": 84}                              # flat attack before growth
DUPLICATE = {"common": 6, "rare": 8, "epic": 12, "mythic": 20}                     # shards from a double
UNLOCK = {"common": 20, "rare": 40, "epic": 80, "mythic": 160}                     # shards to obtain it outright
STAR_COST = {2: (10, 300), 3: (20, 800), 4: (40, 2000), 5: (80, 5000)}             # shards, coins
STAR_BONUS = 25                                                                    # percent of its power per star
MELT = {"common": 10, "rare": 24, "epic": 70, "mythic": 220}                       # essence from the thing itself
MELT_SHARD = {"common": 1, "rare": 2, "epic": 4, "mythic": 9}                      # essence from one shard
MELT_GEM = (2, 6, 18, 54, 160)

# --- Forge ---------------------------------------------------------------------------------------------------

MAX_FORGE = 15
FORGE_CHANCE = (100, 100, 100, 100, 100, 100, 100, 90, 80, 70, 60, 50, 42, 35, 28)  # to +1 ... +15
FORGE_LUCK = 12       # percent added by every failure, until it works
MILESTONES = (7, 10, 12, 15)


def forge_cost(level: int) -> tuple[int, int]:
    """Stones and coins to go from ``level`` to the next one."""
    return 3 + level * 2 + max(0, level - 6) * 4, 60 * (level + 1) + max(0, level - 6) ** 2 * 120


def rarity_of(code: str) -> str:
    if code in WEAPONS:
        return WEAPONS[code].rarity
    if code in MOUNTS:
        return MOUNTS[code].rarity
    from services.lumi import catalog

    return catalog.skin_meta(code)[1]
