"""Các bảng dữ liệu mẫu dùng chung trong hoạt cảnh cơ sở dữ liệu và SQL: (các trường, các hàng)."""

# Dữ liệu rút gọn của ví dụ CSDL âm nhạc
NHAC_SI = (("Aid", "TenNS"), [(1, "Đỗ Nhuận"), (2, "Văn Cao"), (3, "Hoàng Việt"), (4, "Nguyễn Tài Tuệ")])
CA_SI = (("Sid", "TenCS"), [("TK", "Trần Khánh"), ("LD", "Lê Dung"), ("TN", "Tân Nhân"), ("QH", "Quốc Hương")])
BAN_NHAC = (("Mid", "Aid", "TenBN"), [("0001", 1, "Du kích sông Thao"), ("0002", 2, "Trường ca sông Lô"), ("0003", 3, "Tình ca"), ("0004", 4, "Xa khơi"),
                                      ("0005", 1, "Việt Nam quê hương tôi"), ("0006", 2, "Tiến về Hà Nội")])
