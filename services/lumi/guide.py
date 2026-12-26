"""How the pet game works, in short facts with the numbers that are set right now.

LUMI, the customer bot and the staff bot answer from these, so a rule changed in /admin changes the answer.
"""
from __future__ import annotations

from services.lumi import arsenal, battles, idle, rules
from services.lumi.skin_registry import SKIN_REGISTRY


def facts(conf: dict) -> list[tuple]:
    """``(title, text, keywords)``. No price list of the shop here, see ``services.web_prices``."""
    eco, game, boss = conf["economy"], conf["game"], conf["boss"]
    out = [
        ("LUMI-DTH: lượt chat và điểm",
         f"LUMI-DTH là thú cưng 4D của khách DTHub. Mỗi ngày có {eco['free_turns']} lượt chat AI miễn phí; "
         f"từ lượt thứ {eco['free_turns'] + 1} mỗi lượt tốn {eco['turn_fee']} điểm. "
         f"Tối đa {eco['per_day']} tin mỗi ngày. Điểm LUMI kiếm được khi chăm thú và mua hàng, dùng cho các lượt chat thêm. "
         "Mở LUMI bằng nút LUMI cạnh ô nhập tin của bot khách hoặc trang /lumi sau khi xác minh Telegram.",
         "lumi thu cung diem chat ai luot nhan nhan tin free mien phi mot ngay moi ngay"),
        ("Cách kiếm điểm LUMI",
         f"Mỗi 1.000đ của đơn đã thanh toán được {eco['rate']} điểm. Ngoài ra có điểm từ nhiệm vụ ngày và tuần, câu đố, "
         "thành tựu và mời bạn bè. Điểm dùng để mua đồ ăn, skin và lượt chat AI thêm.",
         "lumi pet thu cung kiem tich nhan diem thuong"),
        ("Cách chơi LUMI",
         "Cho LUMI ăn, tắm, chơi và ngủ để lên cấp; làm nhiệm vụ để nhận quà. Mục Phiêu lưu có ải, tháp vô tận, đấu trường, "
         f"Boss và bang hội. LUMI lên tới cấp {rules.MAX_LEVEL} và không bao giờ chết, chỉ đói hoặc buồn ngủ.",
         "lumi pet thu cung huong dan choi nuoi cham soc len cap"),
    ]
    if game["enabled"]:
        out += [
            ("Vũ khí của LUMI",
             f"LUMI có {len(arsenal.SYSTEMS)} hệ vũ khí: " + ", ".join(system.name for system in arsenal.SYSTEMS.values())
             + f", tổng {len(arsenal.WEAPONS)} món. Rèn vũ khí ở Lò rèn để tăng cấp, khảm ngọc và thăng sao.",
             "lumi pet vukhi kiem phao thuong truong cung khien ren cuong hoa lo ren may loai"),
            ("Ấp trứng và 100 hóa hình của LUMI",
             f"LUMI có {len(SKIN_REGISTRY)} hóa hình. Mở trứng sao: Thường {game['rate_common'] / 10:g}%, Hiếm {game['rate_rare'] / 10:g}%, "
             f"Sử Thi {game['rate_epic'] / 10:g}%, Thần Thoại {game['rate_mythic'] / 10:g}%. Chắc chắn có Sử Thi trong {game['pity_epic']} "
             f"trứng và Thần Thoại trong {game['pity_mythic']} trứng.",
             "lumi pet ap trung gacha mo trung ty le skin hoa hinh bao hiem than thoai su thi"),
            ("Ải, tháp và đấu trường của LUMI",
             f"Chiến dịch có {battles.STAGES} ải, sau đó là tháp vô tận. Đấu trường có {game['arena_per_day']} lượt mỗi ngày. "
             f"Mỗi trận ải hoặc tháp tốn {game['energy_cost']} năng lượng. Treo máy gom chiến lợi phẩm tối đa {idle.CAP_MINUTES // 60} giờ.",
             "lumi pet ai thap dau truong pvp phieu luu treo may afk nang luong may ai"),
        ]
        if boss["enabled"]:
            out.append(("Boss thế giới của LUMI",
                        f"Boss thế giới mở lúc {boss['windows']} giờ Việt Nam, mỗi phiên {boss['attempts']} lượt đánh. "
                        "Hết giờ thì vào nhận quà theo hạng sát thương. Bang hội có Boss riêng mỗi tuần.",
                        "lumi pet boss the gioi may gio mo luc nao bang hoi"))
    return out
