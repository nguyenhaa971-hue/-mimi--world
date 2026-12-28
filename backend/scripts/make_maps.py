"""Dựng dữ liệu bản đồ của công cụ bản đồ từ Natural Earth (phạm vi công cộng).

Cần: npm i mapshaper, và năm tệp geojson của https://github.com/nvkelso/natural-earth-vector đặt trong thư mục nguồn:
ne_10m_admin_0_countries_vnm (ranh giới theo quan điểm của Việt Nam), ne_10m_admin_1_states_provinces, ne_10m_populated_places.
Chạy: python backend/scripts/make_maps.py <thư mục nguồn> <đường dẫn tới lệnh mapshaper>
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

SRC, TOOL = Path(sys.argv[1]), sys.argv[2]
OUT = Path(__file__).resolve().parents[1] / "app" / "cong_cu" / "du_lieu"

# Nghị quyết 202/2025/QH15, hiệu lực 1/7/2025: 63 tỉnh thành còn 34
GOP = {
    "Tuyên Quang": ["Hà Giang"], "Lào Cai": ["Yên Bái"], "Thái Nguyên": ["Bắc Kạn"], "Phú Thọ": ["Vĩnh Phúc", "Hòa Bình"], "Bắc Ninh": ["Bắc Giang"], "Hưng Yên": ["Thái Bình"], "Hải Phòng": ["Hải Dương"],
    "Ninh Bình": ["Hà Nam", "Nam Định"], "Quảng Trị": ["Quảng Bình"], "Đà Nẵng": ["Quảng Nam"], "Quảng Ngãi": ["Kon Tum"], "Gia Lai": ["Bình Định"], "Khánh Hòa": ["Ninh Thuận"], "Lâm Đồng": ["Đắk Nông", "Bình Thuận"],
    "Đắk Lắk": ["Phú Yên"], "Thành phố Hồ Chí Minh": ["Bà Rịa - Vũng Tàu", "Bình Dương"], "Đồng Nai": ["Bình Phước"], "Tây Ninh": ["Long An"], "Cần Thơ": ["Sóc Trăng", "Hậu Giang"], "Vĩnh Long": ["Bến Tre", "Trà Vinh"],
    "Đồng Tháp": ["Tiền Giang"], "Cà Mau": ["Bạc Liêu"], "An Giang": ["Kiên Giang"],
}
TO = {old: new for new, olds in GOP.items() for old in olds}
WRONG = {"Vùng Đông Bắc": "Bắc Kạn", "Đông Nam Bộ": "Đồng Nai", "Đồng Bằng Sông Hồng": "Hưng Yên", "Thừa Thiên - Huế": "Thừa Thiên Huế"}  # nguồn ghi nhầm tên vùng vào tên tỉnh
NAMES = {
    "United Kingdom": "Anh", "North Korea": "Triều Tiên", "Dominican Republic": "Cộng hòa Dominicana", "Cyprus": "Síp", "Czechia": "Séc", "Tunisia": "Tunisia", "Taiwan": "Đài Loan (Trung Quốc)", "South Africa": "Nam Phi", "Ireland": "Ireland",
    "United Arab Emirates": "Các Tiểu vương quốc Ả Rập Thống nhất", "Mexico": "Mexico", "Morocco": "Maroc", "Algeria": "Algeria", "Laos": "Lào", "Myanmar": "Myanmar", "Senegal": "Senegal", "Mauritania": "Mauritania", "Benin": "Benin", "Guinea": "Guinea", "Chad": "Chad",
    "New Caledonia": "New Caledonia",
}
ALSO = {"Australia": ["Ô-xtrây-li-a", "Australia"], "Italy": ["I-ta-li-a", "Italia", "Italy"], "United States of America": ["Mỹ", "Hoa Kì", "Mĩ", "USA", "Hợp chủng quốc Hoa Kỳ"], "United Kingdom": ["Vương quốc Anh", "UK"], "Russia": ["Liên bang Nga"],
        "North Korea": ["Bắc Triều Tiên", "CHDCND Triều Tiên"], "Myanmar": ["Myanma", "Mi-an-ma", "Miến Điện"], "Indonesia": ["In-đô-nê-xi-a"], "Philippines": ["Phi-líp-pin"], "Malaysia": ["Ma-lai-xi-a"], "Singapore": ["Xin-ga-po"], "Brunei": ["Bru-nây"],
        "East Timor": ["Ti-mo Lét-xtê", "Timor-Leste"], "Cambodia": ["Cam-pu-chia"], "Brazil": ["Bra-xin", "Brazil"], "Taiwan": ["Đài Loan"], "Switzerland": ["Thuỵ Sĩ"], "Sweden": ["Thuỵ Điển"], "Mongolia": ["Mông Cổ"], "Japan": ["Nhật"], "Argentina": ["Ác-hen-ti-na"],
        "Democratic Republic of the Congo": ["CHDC Congo"], "Ukraine": ["Ukraine", "U-crai-na"], "Poland": ["Balan"]}
DROP = {"Scarborough Reef", "Bir Tawil", "Brazilian Island", "Coral Sea Islands", "Ashmore and Cartier Islands"}  # bãi, đảo tí hon không vẽ được ở tỉ lệ này
INTO = {"Hong Kong S.A.R.": "China", "Macao S.A.R": "China", "Dhekelia Sovereign Base Area": "Cyprus", "Akrotiri Sovereign Base Area": "Cyprus", "US Naval Base Guantanamo Bay": "Cuba"}


def shaped(features, *steps):
    with tempfile.TemporaryDirectory() as tmp:
        a, b = Path(tmp) / "a.json", Path(tmp) / "b.json"
        a.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
        subprocess.run([TOOL, str(a), *steps, "-o", str(b), "format=geojson", "precision=0.001"], check=True, capture_output=True)
        return json.loads(b.read_text())["features"]


def polygons(f):
    g = f["geometry"]
    return [] if not g else g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]


def area(ring):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:]))) / 2


def middle(f):
    """Chỗ đặt nhãn: tâm của mảnh lớn nhất; tâm rơi ra ngoài (Việt Nam hình chữ S) thì lấy điểm giữa của lát cắt ngang rộng nhất."""
    ring = max((p[0] for p in polygons(f)), key=area)
    ys = [y for _, y in ring]
    best = None
    for k in range(3, 18):
        y = min(ys) + (max(ys) - min(ys)) * k / 20
        xs = sorted(a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]) for a, b in zip(ring, ring[1:]) if (a[1] > y) != (b[1] > y))
        for p, q in zip(xs[::2], xs[1::2]):
            score = (q - p) * (1 - abs(k - 10) / 14)
            if best is None or score > best[0]:
                best = score, [round((p + q) / 2, 3), round(y, 3)]
    return best[1]


def packed(f, **more):
    keep = [[[round(x, 3), round(y, 3)] for x, y in ring[:-1]] for p in polygons(f) for ring in p]  # lỗ (hồ, nước nằm trong) là vòng riêng, tô theo luật chẵn lẻ
    return {"ten": f["properties"]["ten"], **more, "nhan": middle(f), "vong": [r for r in keep if len(r) > 2]}


def save(name, value):
    path = OUT / f"{name}.json"
    path.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(name, path.stat().st_size // 1024, "KB")


states = [f for f in json.loads((SRC / "ne_10m_admin_1_states_provinces.geojson").read_text())["features"] if f["properties"]["admin"] == "Vietnam"]
for f in states:
    name = (f["properties"]["name_vi"] or f["properties"]["name"]).strip()
    f["properties"] = {"ten": WRONG.get(name, name)}
assert len({f["properties"]["ten"] for f in states}) == 63
old = shaped(states, "-simplify", "interval=700", "keep-shapes")
save("vn63", [packed(f) for f in sorted(old, key=lambda f: f["properties"]["ten"])])
for f in states:
    f["properties"]["ten"] = TO.get(f["properties"]["ten"], f["properties"]["ten"]).replace("Thừa Thiên Huế", "Huế")
new = shaped(states, "-dissolve", "ten", "-simplify", "interval=700", "keep-shapes")
assert len(new) == 34
save("vn34", [packed(f, gom=GOP.get(f["properties"]["ten"], [])) for f in sorted(new, key=lambda f: f["properties"]["ten"])])

world = json.loads((SRC / "ne_10m_admin_0_countries_vnm.geojson").read_text())["features"]
info = {f["properties"]["ADMIN"]: f["properties"] for f in world}
archipelagos = [p for f in world if f["properties"]["ADMIN"] == "Vietnam" for p in polygons(f) if p[0][0][0] > 110]  # Hoàng Sa, Trường Sa
spot = lambda p: [round(sum(x for x, _ in p[0]) / len(p[0]), 3), round(sum(y for _, y in p[0]) / len(p[0]), 3)]
spots = [spot(p) for p in archipelagos]
save("quan_dao", {"Quần đảo Hoàng Sa": {"thuoc": "Đà Nẵng", "diem": [s for s in spots if s[1] > 14]}, "Quần đảo Trường Sa": {"thuoc": "Khánh Hòa", "diem": [s for s in spots if s[1] <= 14]}})
flat = []
for f in world:
    who = f["properties"]["ADMIN"]
    if who in DROP:
        continue
    f["properties"] = {"ten": INTO.get(who, who)}
    if who == "Vietnam":
        f["geometry"]["coordinates"] = [p for p in polygons(f) if p not in archipelagos]
    flat.append(f)
for name, gap, box in (("khu_vuc", 4000, "60,-16,155,56"), ("the_gioi", 14000, None)):
    done = shaped(flat, "-dissolve", "ten", *(["-clip", f"bbox={box}"] if box else []), "-simplify", f"interval={gap}", "keep-shapes")
    rows = []
    for f in done:
        who = f["properties"]["ten"]
        if not polygons(f):
            continue
        f["properties"]["ten"] = NAMES.get(who, info[who]["NAME_VI"] or who)
        big = max(area(p[0]) for p in polygons(f))
        f["geometry"] = {"type": "MultiPolygon", "coordinates": [p for p in polygons(f) if area(p[0]) >= min(big, (gap / 111000) ** 2 * 3)]}  # bỏ đảo quá nhỏ, luôn giữ mảnh lớn nhất
        rows.append(packed(f, goi=list(dict.fromkeys([*ALSO.get(who, []), info[who]["NAME_VI"] or who, who])), chau=info[who]["CONTINENT"], vung=info[who]["SUBREGION"], hang=info[who]["LABELRANK"]))
    print(name, len(rows), "nước,", sum(len(r) for x in rows for r in x["vong"]), "điểm")
    save(name, sorted(rows, key=lambda r: r["ten"]))

places = []
for f in json.loads((SRC / "ne_10m_populated_places.geojson").read_text())["features"]:
    p = f["properties"]
    if p["ADM0NAME"] == "Vietnam" or p["SCALERANK"] <= 4 or str(p["FEATURECLA"]).startswith("Admin-0 capital"):
        name = (p["NAME_VI"] or p["NAME"]).replace("Thành phố Tây Ninh", "Tây Ninh")
        places.append([name, p["ADM0NAME"], round(f["geometry"]["coordinates"][0], 3), round(f["geometry"]["coordinates"][1], 3), sorted({p["NAME"], p["NAMEASCII"]} - {name})])
save("dia_danh", places)
print(len(places), "địa danh")
