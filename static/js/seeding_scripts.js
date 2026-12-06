/**
 * Phase 17A — Track 1D: 12-Topic Vietnamese Seeding Scripts Kit
 * Exports window.DthSeedingScripts ({ CATEGORIES, getCategories, getTopic, sampleLines, mount })
 * > 220 natural, varied Vietnamese comments across 12 commerce & engagement verticals.
 */
(function (global) {
  "use strict";

  const CATEGORIES = [
    {
      id: "fashion",
      label: "Thời trang / Quần áo",
      icon: "fa-solid fa-shirt",
      lines: [
        "Form này mặc lên gọn dáng ghê shop ơi, có size M cho 54kg không ạ?",
        "Hôm trước mới nhận áo bên shop xong, vải mát tay lắm không bị nhăn luôn",
        "Màu kem ngoài đời có bị mỏng không shop, cho em xin tư vấn thêm với",
        "Đang tìm mẫu mặc đi làm lịch sự mà nhìn bộ này ưng mắt quá trời",
        "Mình cao 1m62 nặng 50kg mặc size S hay M thì đẹp vậy shop?",
        "Đường may nhìn nét thật sự, giá này quá mềm so với chất lượng",
        "Shop có ship hỏa tốc nội thành không ạ, tối mai em cần mặc đi tiệc",
        "Mua lần thứ 3 bên shop rồi vẫn chưa thất vọng lần nào luôn á",
        "Vải này giặt máy có bị xù lông không mọi người ơi?",
        "Màu đen còn đủ size không shop, ib tư vấn giúp em set này nha",
        "Nhìn mẫu mặc tôn da quá, phân vân giữa màu be với màu rêu ghê",
        "Nhận hàng hôm qua mặc thử vừa in không phải sửa lai luôn",
        "Cổ áo may đứng form đẹp quá, mặc đi chơi hay đi làm đều hợp",
        "Cho em đặt 1 set màu trắng size L nha shop, check tin nhắn giúp em",
        "Áo này phối với quần jeans ống rộng chắc xinh xỉu luôn",
        "Hàng chuẩn y hình không khác tí nào, đóng gói cũng thơm và chỉn chu",
        "Chiều cao 1m55 mặc đầm này dài tới đâu vậy shop ơi?",
        "Đợi mãi mẫu này mới restock, chốt nhanh kẻo lại hết size M",
        "Chất liệu mặc mùa hè có thoáng không ạ, em hay ra mồ hôi",
        "Shop tư vấn nhiệt tình, giao hàng nhanh nữa, 10 điểm luôn"
      ]
    },
    {
      id: "cosmetics",
      label: "Mỹ phẩm / Skincare",
      icon: "fa-solid fa-sparkles",
      lines: [
        "Da dầu mụn ẩn dùng dòng này có bị bí lỗ chân lông không shop ơi?",
        "Mình dùng hết 1 lọ rồi thấy da dịu hẳn, sáng nay lại quay lại mua thêm",
        "Chất kem thấm nhanh không bị nhờn rít, bôi trước khi makeup siêu mượt",
        "Da nhạy cảm mới tập treatment có dùng được em này không ạ?",
        "Shop có gửi kèm tem phụ và hướng dẫn routine sáng tối không?",
        "Hôm trước nghe bạn giới thiệu dùng thử mà bất ngờ thật, da mịn rõ sau 2 tuần",
        "Mùi thơm nhẹ dễ chịu lắm chứ không bị nồng hương liệu đâu",
        "Combo sữa rửa mặt với serum này dùng chung buổi tối ổn áp không shop?",
        "Mình thuộc tuýp da hỗn hợp thiên khô dùng loại này giữ ẩm tốt ghê",
        "Đóng gói chống sốc kỹ càng, check mã chuẩn hàng chính hãng yên tâm hẳn",
        "Dùng đều đặn gần tháng thấy vết thâm mờ đi kha khá luôn á",
        "Bầu bí có dùng được dòng dưỡng ẩm này không shop tư vấn giúp em với",
        "Lọ dung tích này dùng ngày 2 lần chắc được tầm 2 tháng hơn nhỉ",
        "Giá đang ưu đãi tốt quá, mua sẵn 2 chai dùng dần cho tiết kiệm",
        "Kem chống nắng này nâng tone tự nhiên không bị vệt trắng, rất ưng",
        "Shop giao nhanh cực kỳ, đặt hôm qua mà trưa nay đã nhận được rồi",
        "Tối nào cũng skincare bằng em này, sáng dậy da căng bóng thích lắm",
        "Cho em xin link đặt combo kèm quà tặng dùng thử nha shop"
      ]
    },
    {
      id: "snacks",
      label: "Đồ ăn vặt / Ăn uống",
      icon: "fa-solid fa-cookie-bite",
      lines: [
        "Nhìn đĩa đồ ăn vặt buổi đêm mà đói bụng chịu không nổi luôn á",
        "Mới nhận 2 hũ chiều nay mà ngồi xem phim ăn vèo phát gần hết nửa hũ rồi",
        "Vị mặn ngọt vừa miệng lắm không bị gắt, giòn rụm luôn mọi người ơi",
        "Shop có loại ít cay cho người không ăn được cay nhiều không ạ?",
        "Đặt thử 1 combo về văn phòng mà cả team khen nức nở đòi đặt chung tiếp",
        "Hạn sử dụng mới tinh, mở nắp ra mùi thơm phức hấp dẫn ghê",
        "Hũ đóng seal cẩn thận lắm, ship tỉnh mà không bị vụn hay ỉu chút nào",
        "Món này nhâm nhi cuối tuần uống trà đá là hết bài luôn",
        "Cho em 2 bịch vị phô mai với 1 bịch rong biển nha shop",
        "Gia vị tẩm ướp đậm đà thật sự, ăn một miếng là muốn ăn thêm miếng nữa",
        "Mua lần trước ăn ghiền quá nay quay lại gom luôn 5 gói về trữ",
        "Shop có freeship khi mua từ 3 hũ không ạ?",
        "Ngon ngoài mong đợi luôn, sạch sẽ rõ nguồn gốc nên ăn rất yên tâm",
        "Đồ ăn vặt kiểu này mang đi picnic với bạn bè thì chuẩn không cần chỉnh",
        "Mình thích nhất là không bị ngấy dầu, ăn nhiều vẫn thấy nhẹ bụng",
        "Nhìn topping phủ đều nhìn đã con mắt quá shop ơi",
        "Gửi nhanh giúp em trước cuối tuần để mang về quê nha shop",
        "Vị truyền thống vẫn là chân ái, cả nhà mình ai cũng khen ngon"
      ]
    },
    {
      id: "tech_accessories",
      label: "Phụ kiện điện thoại / Công nghệ",
      icon: "fa-solid fa-mobile-screen-button",
      lines: [
        "Củ sạc này có hỗ trợ sạc nhanh PD cho iPhone 15 Pro Max không shop?",
        "Mua cáp sạc bên shop dùng hơn nửa năm vẫn bền chắc, không bị báo phụ kiện lạ",
        "Tai nghe đeo êm tai, bass nghe rõ mà pin trụ được cả ngày làm việc luôn",
        "Ốp lưng cầm đầm tay, viền camera nhô cao bảo vệ máy tốt lắm",
        "Sạc dự phòng dung lượng chuẩn, sạc được gần 3 lần đầy pin rất tiện đi công tác",
        "Chính sách bảo hành lỗi 1 đổi 1 áp dụng trong bao lâu vậy shop ơi?",
        "Cường lực tự dán khung căn chuẩn khít màn hình, không bị bọt khí luôn",
        "Nhìn thiết kế tối giản sang thật, để trên bàn làm việc gọn gàng hẳn",
        "Shop có bản hỗ trợ sạc không dây MagSafe lực hút mạnh không ạ?",
        "Dây bọc dù dày dặn nhìn rất chắc chắn, chống rối tốt",
        "Nhiệt độ máy khi sạc có bị nóng nhiều không các bác đã mua cho em xin review",
        "Mình mới mua tuần trước thấy sạc mát máy lắm, đóng gói có tem bảo hành đầy đủ",
        "Giá tầm này mà hoàn thiện nhôm nguyên khối thì quá hời luôn",
        "Đặt thêm 1 bộ để sẵn ở công ty cho khỏi phải mang đi mang lại",
        "Kết nối Bluetooth nhanh, mở nắp là tự ghép đôi luôn rất mượt",
        "Chân sạc gập gọn bỏ túi xách không lo trầy đồ khác, cực kỳ tinh tế",
        "Shop tư vấn chọn đúng công suất phù hợp với máy, rất chuyên nghiệp",
        "Giao hàng siêu nhanh, test thử mọi tính năng đều hoạt động trơn tru"
      ]
    },
    {
      id: "shoes_bags",
      label: "Giày dép / Túi xách",
      icon: "fa-solid fa-bag-shopping",
      lines: [
        "Đế giày này đi bộ nhiều cả ngày có bị đau gót không shop ơi?",
        "Túi đựng vừa laptop 14 inch với sổ tay không ạ, em hay mang đi làm",
        "Da mềm mịn không bị mùi khó chịu, khóa kéo trơn tru lắm luôn",
        "Chân mình dài 24cm đi size 38 hay 39 thì thoải mái vậy shop?",
        "Nhận đôi giày bất ngờ thật, form ôm chân gọn mà cực kỳ nhẹ",
        "Dây đeo túi có chỉnh được độ dài để đeo chéo lẫn đeo vai không ạ?",
        "Màu nâu cà phê ngoài đời sang xỉu, phối đồ công sở cực hợp",
        "Đế có rãnh chống trơn trượt đi trời mưa yên tâm hẳn",
        "Đường chỉ may quai túi chắc chắn, đựng đồ nặng vẫn giữ form đẹp",
        "Hộp giày đóng cứng cáp không bị móp méo, mua làm quà tặng rất ổn",
        "Mẫu sneaker này hack chiều cao nhẹ mà nhìn vẫn tự nhiên ghê",
        "Ngăn bên trong chia khoa học, có ngăn khóa kéo đựng ví rất an toàn",
        "Shop hỗ trợ đổi size nếu mang không vừa chứ ạ?",
        "Mình mang đôi này đi du lịch đi bộ hơn 10 nghìn bước mà chân vẫn êm ru",
        "Màu trắng kem dễ phối mọi loại quần áo, nhìn trẻ trung năng động",
        "Nhìn ảnh thật khách feedback đẹp y chang hình mẫu luôn",
        "Chất da chống thấm nước nhẹ, lau khăn ẩm là sạch bóng",
        "Chốt ngay 1 em màu đen cơ bản, dùng đi làm quanh năm không lỗi mốt"
      ]
    },
    {
      id: "smart_home",
      label: "Gia dụng thông minh",
      icon: "fa-solid fa-house-laptop",
      lines: [
        "Máy hoạt động có êm không shop, nhà mình có bé nhỏ hay ngủ trưa",
        "Từ ngày mua em này về tiết kiệm bao nhiêu thời gian dọn dẹp mỗi tối",
        "Thiết kế nhỏ gọn để góc bếp nhìn hiện đại hẳn căn nhà lên",
        "Công suất này dùng cho phòng khoảng 25m2 có đủ mạnh không ạ?",
        "Lắp đặt cực kỳ đơn giản, mình tự làm theo hướng dẫn 5 phút là xong",
        "Cảm biến nhạy lắm, dùng thực tế thấy tiện hơn hẳn loại truyền thống",
        "Dễ tháo rời các bộ phận để vệ sinh, không bị bám bẩn góc khuất",
        "Tiền điện mỗi tháng có tốn nhiều không mọi người dùng rồi cho xin ý kiến ạ",
        "Mình dùng được 2 tháng thấy chạy ổn định, tiết kiệm điện bất ngờ luôn",
        "Vật liệu nhựa dày dặn hoàn thiện kỹ, cầm lên thấy chắc tay lắm",
        "Có chế độ hẹn giờ tự ngắt an toàn nên đi ra ngoài cũng yên tâm",
        "Hàng có sẵn phụ kiện thay thế sau này không shop ơi?",
        "Đúng là đồ gia dụng thông minh, mua sớm hơn thì đỡ vất vả biết bao nhiêu",
        "Giao hàng đóng thùng xốp cẩn thận, mở ra nguyên vẹn không trầy xước",
        "Mẹ mình dùng thử xong khen mãi, bảo đặt thêm 1 cái gửi về nhà ngoại",
        "Nút bấm cảm ứng rõ ràng, người lớn tuổi trong nhà cũng dễ thao tác",
        "Giá đang sale tốt quá, đáng đồng tiền bát gạo từng nghìn luôn",
        "Chế độ bảo hành chính hãng rõ ràng, shop hỗ trợ hướng dẫn nhiệt tình"
      ]
    },
    {
      id: "food_cafe_review",
      label: "Review quán ăn / Quán cafe",
      icon: "fa-solid fa-mug-hot",
      lines: [
        "Quán này hôm cuối tuần mình mới ghé xong, không gian chill chụp góc nào cũng đẹp",
        "Nhìn ly đồ uống decor tinh tế quá, cuối tuần rủ hội bạn qua thử ngay",
        "Cho mình xin địa chỉ cụ thể với giờ mở cửa của quán với ạ",
        "Đồ ăn nêm nếm đậm đà chuẩn vị, giá cả cũng hợp lý so với mặt bằng chung",
        "Nhân viên quán dễ thương nhiệt tình, lên món nhanh không phải đợi lâu",
        "Món nước signature của quán uống thanh mát không bị ngọt gắt, cực kỳ ưng",
        "Quán có chỗ gửi xe ô tô thuận tiện không mọi người ơi?",
        "View tầng 2 buổi chiều đón nắng đẹp mê ly, ngồi làm việc cả buổi rất thoải mái",
        "Bánh ngọt nướng mới mỗi ngày thơm lừng, ăn kèm trà đào quá hợp",
        "Đã lưu lại địa chỉ để tối nay dẫn gia đình đi ăn đổi gió",
        "Hôm trước đi ăn thử món đặc sản ở đây xong giờ vẫn còn thèm",
        "Không gian rộng rãi thoáng mát, có phòng riêng cho nhóm đông người rất tiện",
        "Giá menu niêm yết rõ ràng, phần ăn đầy đặn hai người ăn no căng",
        "Nhạc quán mở nhẹ nhàng vừa phải, nói chuyện với bạn bè rất dễ chịu",
        "Wifi mạnh có nhiều ổ cắm điện, dân văn phòng ra chạy deadline hết sảy",
        "Quán có đặt bàn trước cuối tuần không ạ sợ đông hết chỗ đẹp",
        "Chấm 9.5/10 từ chất lượng món ăn tới thái độ phục vụ luôn",
        "Ai đi qua khu này nhất định nên ghé thử một lần, đảm bảo không thất vọng"
      ]
    },
    {
      id: "mom_baby",
      label: "Mẹ & Bé",
      icon: "fa-solid fa-baby",
      lines: [
        "Chất vải cotton mềm mịn không xù, mặc cho bé sơ sinh rất an toàn da",
        "Bé nhà mình 9 tháng nặng 8.5kg thì chọn size nào vừa thoải mái ạ?",
        "Sản phẩm có chứng nhận an toàn không BPA cho bé gặm nướu không shop?",
        "Mình mua cho bé dùng thử mà trộm vía con hợp tác thích mê luôn",
        "Thiết kế bo tròn không có góc sắc nhọn, bố mẹ yên tâm cho con tự chơi",
        "Bỉm thấm hút tốt ban đêm không bị tràn lưng, bé ngủ thẳng giấc tới sáng",
        "Đồ ăn dặm nguyên liệu tự nhiên không phụ gia, mùi thơm nhẹ bé dễ ăn",
        "Các mẹ có con tầm 1 tuổi dùng loại này thấy ổn không cho em xin review với",
        "Shop đóng gói sạch sẽ kỹ lưỡng, có hướng dẫn vệ sinh tiệt trùng chi tiết",
        "Cầm nhẹ tay, màu sắc pastel dịu mắt nhìn cưng xỉu luôn á",
        "Mình mua làm quà đầy tháng cho cháu mà ai cũng khen tinh tế thiết thực",
        "Dễ giặt sạch vết sữa và đồ ăn, phơi nhanh khô cực kỳ tiện mùa mưa",
        "Hạn sử dụng còn dài miên man, nhập khẩu chính ngạch nên rất yên tâm",
        "Đai đỡ lưng phân bổ lực đều, bế bé đi siêu thị lâu mà mẹ đỡ mỏi hẳn",
        "Shop tư vấn đúng độ tuổi phát triển của bé, không chèo kéo mua thừa",
        "Giao hàng nhanh đúng hẹn, đúng lúc nhà sắp hết đồ cho con dùng",
        "Bé mặc đi nhà trẻ cô giáo cũng hỏi mua ở đâu mà vải mát thế",
        "Chắc chắn sẽ ủng hộ shop dài dài trong hành trình nuôi con nhỏ"
      ]
    },
    {
      id: "health_supplements",
      label: "Thực phẩm chức năng / Sức khỏe",
      icon: "fa-solid fa-heart-pulse",
      lines: [
        "Dòng này uống vào buổi sáng sau ăn hay trước khi ngủ thì hấp thu tốt hơn ạ?",
        "Mình duy trì uống đều 1 liệu trình thấy ngủ sâu giấc và đỡ mỏi mắt hẳn",
        "Có tem chống giả và hóa đơn đầy đủ không shop, em mua biếu bố mẹ",
        "Viên uống kích thước nhỏ dễ nuốt, không bị mùi tanh khó chịu đâu mọi người",
        "Người lớn tuổi huyết áp ổn định có dùng kết hợp hàng ngày được không shop?",
        "Mẹ mình dùng hộp thứ 2 rồi thấy khớp gối đỡ kêu lục cục, đi bộ nhẹ nhàng hơn",
        "Thành phần ghi rõ hàm lượng minh bạch, đọc bảng thành phần thấy rất yên tâm",
        "Dân văn phòng ngồi máy tính nhiều bổ sung em này thấy tỉnh táo hơn hẳn",
        "Hộp đóng gói chắc chắn, có gói hút ẩm bảo quản viên uống không bị dính",
        "Liệu trình chuẩn nên uống liên tục mấy tháng rồi nghỉ vậy shop tư vấn giúp em",
        "Mùi vị thanh nhẹ dễ uống, pha nước ấm buổi sáng cực kỳ tiện lợi",
        "Mình hay tập gym dùng bổ sung thấy phục hồi cơ tốt, đỡ uể oải cuối ngày",
        "Date mới nhất luôn, shop giao hàng nhanh và tư vấn cách uống rất kỹ",
        "Mua combo 2 hộp được giá tốt hơn nhiều, chia ra mỗi ngày rất tiết kiệm",
        "Đã kiểm tra mã vạch chuẩn hàng chính hãng 100%, rất hài lòng",
        "Cảm giác cơ thể nhẹ nhàng ăn ngon miệng hơn sau khoảng 3 tuần sử dụng",
        "Shop trả lời tin nhắn nhanh, giải đáp cặn kẽ từng thắc mắc về liều lượng",
        "Sản phẩm tốt cho sức khỏe nên đầu tư đều đặn cho cả gia đình"
      ]
    },
    {
      id: "gaming_acc",
      label: "Game / ACC / Nạp game",
      icon: "fa-solid fa-gamepad",
      lines: [
        "Nạp bên này uy tín tốc độ bàn thờ, chuyển khoản xong chưa tới 1 phút đã nhận đủ",
        "Shop có hỗ trợ lên độ hot nhanh trong ngày để kịp đua bảng xếp hạng không ạ?",
        "Mới test gói đầu tiên xong thấy chạy mượt uy tín quá, chuẩn bị làm thêm gói lớn",
        "ACC trắng thông tin đổi mật khẩu sạch sẽ, skin đẹp đúng mô tả 100%",
        "Giá gói ở đây mềm hơn nhiều chỗ khác mà hệ thống tự động không phải chờ đợi",
        "Có bảo hành tụt và hỗ trợ qua Zalo 24/7 nên anh em nạp cực kỳ yên tâm",
        "Hôm qua vừa làm combo lên đồ với tăng tương tác xong, vào trận nhìn chất lừ",
        "Hệ thống quét QR tự động duyệt ngay giữa đêm luôn, quá đỉnh",
        "Đã giới thiệu cho cả quân đoàn qua đây dùng, ai cũng khen nhanh và chuẩn",
        "Cho em hỏi chỉ cần nhập đúng UID là chạy tự động, không cần đưa mật khẩu đúng không ạ?",
        "Chuẩn rồi bác ơi, không cần mật khẩu nên cực kỳ an toàn cho nick chính",
        "Tỷ lệ quy đổi rõ ràng minh bạch, không phát sinh phụ phí ẩn nào cả",
        "Mình làm khách quen mấy tháng nay rồi, lên hạng VIP còn được giảm thêm nữa",
        "Đặt đơn xong có trang theo dõi tiến độ trực tiếp luôn rất chuyên nghiệp",
        "Anh em nào đang cần cày sự kiện kịp deadline cứ mạnh dạn chốt bên này nhé",
        "Hỗ trợ xử lý nhanh gọn nếu nhập nhầm mã, chăm sóc khách hàng 10 điểm",
        "Nhìn bảng giá công khai rõ ràng dễ chọn gói phù hợp túi tiền học sinh sinh viên",
        "Uy tín đã được kiểm chứng, giao dịch mượt từ lúc thanh toán tới khi hoàn tất"
      ]
    },
    {
      id: "livestream_close",
      label: "Livestream Chốt Đơn Nhanh",
      icon: "fa-solid fa-tower-broadcast",
      lines: [
        "Chốt mã 01 màu đen size M nha shop ơi, đừng bỏ sót đơn em!",
        "Giơ lại gần mã 02 cho em xem kỹ chất vải với shop ơi",
        "Giá trên live này quá hời luôn, chốt liền tay kẻo hết suất ưu đãi",
        "Em đã đặt thành công trong giỏ hàng rồi, shop ưu tiên gửi sớm giúp em nha",
        "Mã 03 còn hàng không ạ, thấy báo sắp hết rồi nhanh tay quá mọi người",
        "Chốt thêm 1 combo nữa cho chị gái cùng phòng nha shop",
        "Live hôm nay nhiều deal xịn thật sự, săn được mã giảm giá thích quá",
        "Shop thử lên dáng mẫu số 04 cho mọi người cùng xem đi ạ",
        "Đợi mãi phiên live tối nay mới có mã freeship, chốt luôn 2 bộ",
        "Em mới bấm mua xong, kiểm tra đơn giúp em với nha shop",
        "Màu hồng pastel lên cam đẹp quá trời, chốt mã 05 màu hồng ạ",
        "Mọi người ơi mã này mình mua tuần trước rồi đẹp lắm, cứ mạnh dạn chốt đi",
        "Shop giữ giúp em 1 suất giá ưu đãi trên live nha, đang bấm thanh toán",
        "Combo 3 món giá này rẻ bất ngờ, gom nhanh không hết deal mọi người ơi",
        "Cảm ơn shop tư vấn đúng size, chốt đơn xong xuôi rồi ạ",
        "Ghim lại link mã đầu tiên giúp em với em mới vào xem live",
        "Quà tặng kèm phiên live hôm nay xịn quá, đặt ngay 1 đơn ủng hộ shop",
        "Chất lượng bên shop thì miễn bàn rồi, cứ có deal live là vào săn liền",
        "Chốt mã 06 kèm màu be nha shop, đã hoàn tất thanh toán",
        "Xem live cuốn quá, tư vấn rõ ràng từng chi tiết nên quyết định mua rất nhanh"
      ]
    },
    {
      id: "content_praise",
      label: "Khen Content / Kéo Tương Tác Tự Nhiên",
      icon: "fa-solid fa-thumbs-up",
      lines: [
        "Nội dung chia sẻ ngắn gọn mà cực kỳ dễ hiểu, cảm ơn bạn nhiều nhé",
        "Lướt tới clip này phải dừng lại xem hết vì nói đúng trọng tâm quá",
        "Mẹo hay thật sự, áp dụng thử ngay tối nay luôn mới được",
        "Quay dựng mượt mà, màu sắc với âm thanh đều chỉn chu chuyên nghiệp ghê",
        "Đã thả tim và lưu lại để lúc cần mở ra xem lại cho tiện",
        "Đúng thông tin mình đang tìm suốt mấy hôm nay, cảm ơn kênh rất nhiều",
        "Cách truyền đạt tự nhiên gần gũi, xem không bị chán chút nào",
        "Ra thêm phần 2 chia sẻ sâu hơn về chủ đề này đi bạn ơi!",
        "Kiến thức thực chiến thế này xứng đáng lên xu hướng luôn",
        "Xem xong mở mang ra bao nhiêu thứ, trước giờ toàn làm sai cách",
        "Giọng đọc truyền cảm dễ nghe lắm, bấm follow kênh liền luôn",
        "Tag nhỏ bạn thân vào xem chung chứ hay quá không giữ một mình được",
        "Mỗi lần kênh ra bài mới đều chất lượng và có tâm thật sự",
        "Tóm tắt rõ ràng từng bước một, người mới bắt đầu cũng làm theo được ngay",
        "Cảm ơn chia sẻ chân thành không màu mè, cực kỳ hữu ích luôn",
        "Đỉnh thật sự, 1 phút video mà giá trị bằng cả buổi ngồi tìm hiểu",
        "Ai thấy bài này đúng với mình cho xin một tương tác đi nào",
        "Chúc kênh ngày càng phát triển và ra thêm nhiều nội dung chất lượng nhé",
        "Lưu ngay vào mục yêu thích, cuối tuần có thời gian sẽ làm theo từng bước",
        "Góc nhìn rất mới mẻ và thực tế, đọc bình luận của mọi người cũng học thêm được nhiều"
      ]
    }
  ];

  const COUNT_PRESETS = [
    { value: 5, label: "5 dòng" },
    { value: 10, label: "10 dòng" },
    { value: 15, label: "15 dòng" },
    { value: 0, label: "Tất cả" }
  ];

  function getCategories() {
    return CATEGORIES.map(function (c) {
      return {
        id: c.id,
        label: c.label,
        icon: c.icon,
        count: c.lines.length,
        lines: c.lines.slice()
      };
    });
  }

  function getTopic(topicId) {
    const key = String(topicId || "").trim().toLowerCase();
    return CATEGORIES.find(function (c) { return c.id === key; }) || CATEGORIES[0];
  }

  function shuffleArray(arr) {
    const out = arr.slice();
    for (let i = out.length - 1; i > 0; i -= 1) {
      const j = Math.floor(Math.random() * (i + 1));
      const tmp = out[i];
      out[i] = out[j];
      out[j] = tmp;
    }
    return out;
  }

  function normalizeLineKey(line) {
    return String(line || "").trim().replace(/\s+/g, " ").toLowerCase();
  }

  function sampleLines(topicId, count, options) {
    const opts = options || {};
    const topic = getTopic(topicId);
    const excludeSet = new Set(
      (opts.exclude || []).map(normalizeLineKey).filter(Boolean)
    );
    const pool = topic.lines.filter(function (line) {
      return !excludeSet.has(normalizeLineKey(line));
    });
    const source = pool.length > 0 ? pool : topic.lines.slice();
    const ordered = opts.shuffle ? shuffleArray(source) : source.slice();
    const limit = Number(count || 0);
    if (!Number.isFinite(limit) || limit <= 0 || limit >= ordered.length) {
      return ordered;
    }
    return ordered.slice(0, limit);
  }

  function resolveElement(elOrSelector) {
    if (!elOrSelector) return null;
    if (typeof elOrSelector === "string") {
      return document.querySelector(elOrSelector);
    }
    return elOrSelector instanceof Element ? elOrSelector : null;
  }

  function dispatchTextareaSync(textareaEl) {
    if (!textareaEl) return;
    textareaEl.dispatchEvent(new Event("input", { bubbles: true }));
    textareaEl.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function dedupeLines(lines) {
    const seen = new Set();
    const result = [];
    for (let i = 0; i < lines.length; i += 1) {
      const clean = String(lines[i] || "").trim();
      if (!clean) continue;
      const key = normalizeLineKey(clean);
      if (seen.has(key)) continue;
      seen.add(key);
      result.push(clean);
    }
    return result;
  }

  function mount(textareaElOrSel, containerElOrSel, options) {
    const textareaEl = resolveElement(textareaElOrSel);
    const containerEl = resolveElement(containerElOrSel);
    if (!textareaEl || !containerEl) return null;

    const opts = options || {};
    const totalTemplates = CATEGORIES.reduce(function (sum, c) {
      return sum + c.lines.length;
    }, 0);

    let selectedTopicId = opts.defaultTopic || CATEGORIES[0].id;
    let selectedCount = Number.isFinite(opts.defaultCount) ? opts.defaultCount : 10;

    containerEl.innerHTML = "";

    const root = document.createElement("div");
    root.className = "dth-seeding-kit";
    root.setAttribute("data-seeding-kit", "1");

    const head = document.createElement("div");
    head.className = "dth-seeding-head";
    head.innerHTML =
      '<span class="dth-seeding-title"><i class="fa-solid fa-comment-dots" aria-hidden="true"></i> Kho 12 Kịch Bản Bình Luận Seeding</span>' +
      '<span class="dth-seeding-meta">' + totalTemplates + " mẫu · 12 ngành</span>";

    const controls = document.createElement("div");
    controls.className = "dth-seeding-controls";

    const select = document.createElement("select");
    select.className = "dth-seeding-select";
    select.setAttribute("aria-label", "Chọn chủ đề kịch bản bình luận");
    CATEGORIES.forEach(function (cat, idx) {
      const opt = document.createElement("option");
      opt.value = cat.id;
      opt.textContent = (idx + 1) + ". " + cat.label + " (" + cat.lines.length + " mẫu)";
      if (cat.id === selectedTopicId) opt.selected = true;
      select.appendChild(opt);
    });

    const countGroup = document.createElement("div");
    countGroup.className = "dth-seeding-counts";
    countGroup.setAttribute("role", "group");
    countGroup.setAttribute("aria-label", "Chọn số dòng chèn");

    const countButtons = [];
    COUNT_PRESETS.forEach(function (preset) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "dth-seeding-count-btn" + (preset.value === selectedCount ? " is-active" : "");
      btn.setAttribute("data-count", String(preset.value));
      btn.setAttribute("aria-pressed", preset.value === selectedCount ? "true" : "false");
      btn.textContent = preset.label;
      btn.addEventListener("click", function () {
        selectedCount = preset.value;
        countButtons.forEach(function (b) {
          const active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-pressed", active ? "true" : "false");
        });
      });
      countButtons.push(btn);
      countGroup.appendChild(btn);
    });

    controls.appendChild(select);
    controls.appendChild(countGroup);

    const actions = document.createElement("div");
    actions.className = "dth-seeding-actions";

    const btnInsert = document.createElement("button");
    btnInsert.type = "button";
    btnInsert.className = "dth-seeding-btn-primary";
    btnInsert.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i> <span>Chèn 1 Chạm</span>';

    const btnShuffle = document.createElement("button");
    btnShuffle.type = "button";
    btnShuffle.className = "dth-seeding-btn-secondary";
    btnShuffle.innerHTML = '<i class="fa-solid fa-shuffle" aria-hidden="true"></i> <span>Trộn Ngẫu Nhiên</span>';

    const btnAppend = document.createElement("button");
    btnAppend.type = "button";
    btnAppend.className = "dth-seeding-btn-secondary";
    btnAppend.innerHTML = '<i class="fa-solid fa-plus" aria-hidden="true"></i> <span>Thêm Tiếp</span>';

    const feedback = document.createElement("div");
    feedback.className = "dth-seeding-feedback";
    feedback.setAttribute("aria-live", "polite");
    feedback.hidden = true;

    function showFeedback(msg) {
      feedback.textContent = msg;
      feedback.hidden = false;
    }

    function applyLines(mode) {
      selectedTopicId = select.value || CATEGORIES[0].id;
      const topic = getTopic(selectedTopicId);
      const existing = dedupeLines(String(textareaEl.value || "").split(/\r?\n/));

      let nextLines;
      if (mode === "append") {
        const picked = sampleLines(selectedTopicId, selectedCount, {
          shuffle: true,
          exclude: existing
        });
        nextLines = dedupeLines(existing.concat(picked));
        showFeedback("Đã thêm " + (nextLines.length - existing.length) + " bình luận mới (" + topic.label + "). Tổng: " + nextLines.length + " dòng.");
      } else if (mode === "shuffle") {
        nextLines = dedupeLines(sampleLines(selectedTopicId, selectedCount, { shuffle: true }));
        showFeedback("Đã trộn ngẫu nhiên " + nextLines.length + " bình luận không trùng lặp (" + topic.label + ").");
      } else {
        nextLines = dedupeLines(sampleLines(selectedTopicId, selectedCount, { shuffle: false }));
        showFeedback("Đã chèn " + nextLines.length + " bình luận chuẩn tự nhiên (" + topic.label + ").");
      }

      textareaEl.value = nextLines.join("\n");
      dispatchTextareaSync(textareaEl);
      if (typeof opts.onInsert === "function") {
        opts.onInsert({ topic: topic, lines: nextLines, mode: mode });
      }
    }

    select.addEventListener("change", function () {
      selectedTopicId = select.value;
    });

    btnInsert.addEventListener("click", function () { applyLines("replace"); });
    btnShuffle.addEventListener("click", function () { applyLines("shuffle"); });
    btnAppend.addEventListener("click", function () { applyLines("append"); });

    actions.appendChild(btnInsert);
    actions.appendChild(btnShuffle);
    actions.appendChild(btnAppend);

    root.appendChild(head);
    root.appendChild(controls);
    root.appendChild(actions);
    root.appendChild(feedback);
    containerEl.appendChild(root);

    return {
      root: root,
      insert: function () { applyLines("replace"); },
      shuffle: function () { applyLines("shuffle"); },
      append: function () { applyLines("append"); },
      setTopic: function (topicId) {
        const t = getTopic(topicId);
        selectedTopicId = t.id;
        select.value = t.id;
      }
    };
  }

  global.DthSeedingScripts = {
    CATEGORIES: CATEGORIES,
    getCategories: getCategories,
    getTopic: getTopic,
    sampleLines: sampleLines,
    mount: mount
  };
})(window);
