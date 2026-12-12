"""🏙 Ketoshop kuryeri narxi — Toshkent tumaniga qarab (egasi, 2026-12-12:
"Shayxontoxur, olmazor va chilonzor uchun 30.000 so'm, qolgan tumanlar uchun
35.000 so'm, sabab sifatida obhavo va yoqilg'ini ko'rsatish kerak ... istalgan
tumanga istalgan narx belgilash imkoniyati adminlar uchun").

* Tuman — mijoz pinining shu 12 tuman chegarasidan qaysi biriga tushishi bilan
  (OpenStreetMap tuman relation'lari, ~100 m aniqlikda soddalashtirilgan).
  Pin yo'q bo'lsa — manzil matnidagi tuman nomi bilan.
* Tuman topilmasa (shahar chekkasi, shahardan tashqarida, noma'lum) — OTHER
  narxi. Shahardan tashqarida bunga courier_zone.extra_fee (har km) qo'shiladi.
* FREE_DELIVERY_FROM (800 000) dan asosiy narx bepul — avvalgidek
  (handlers/cart.delivery_fee_for).
* Admin narxni o'zgartiradi: bot «🏙 Tuman narxlari» (/tuman_narx) yoki
  /admin/api/district-fees. Narxlar district_fees jadvalida; delivery_fee_for
  sinxron, shuning uchun ular jarayon xotirasida (_overrides) turadi — ishga
  tushishda load(), o'zgartirishda set_fee() yangilaydi. Bot va sayt bitta
  jarayonda, shuning uchun ikkalasi bir xil narxni ko'radi.
"""
from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

OTHER = "boshqa"

# key: (lotincha, kirillcha, ruscha)
NAMES: dict[str, tuple[str, str, str]] = {
    "shayxontohur": ("Shayxontohur", "Шайхонтоҳур", "Шайхантахур"),
    "olmazor": ("Olmazor", "Олмазор", "Алмазар"),
    "chilonzor": ("Chilonzor", "Чилонзор", "Чиланзар"),
    "uchtepa": ("Uchtepa", "Учтепа", "Учтепа"),
    "yakkasaroy": ("Yakkasaroy", "Яккасарой", "Яккасарай"),
    "mirobod": ("Mirobod", "Миробод", "Мирабад"),
    "yunusobod": ("Yunusobod", "Юнусобод", "Юнусабад"),
    "mirzo_ulugbek": ("Mirzo Ulug'bek", "Мирзо Улуғбек", "Мирзо-Улугбек"),
    "yashnobod": ("Yashnobod", "Яшнобод", "Яшнабад"),
    "sergeli": ("Sergeli", "Сергели", "Сергели"),
    "bektemir": ("Bektemir", "Бектемир", "Бектемир"),
    "yangihayot": ("Yangihayot", "Янгиҳаёт", "Янгихаят"),
    OTHER: ("Boshqa joylar", "Бошқа жойлар", "Другие места"),
}

DEFAULT_FEES: dict[str, int] = {key: 35_000 for key in NAMES}
DEFAULT_FEES.update({"shayxontohur": 30_000, "olmazor": 30_000, "chilonzor": 30_000})

# Pin yo'q bo'lsa — manzil matnidan (kichik harfda, apostroflarsiz qidiriladi).
KEYWORDS: dict[str, tuple[str, ...]] = {
    "shayxontohur": ("shayxontohur", "shayxontoxur", "shayhontohur", "shayxontaxur", "шайхонтоҳур",
                     "шайхонтохур", "шайхантахур", "шайхантаур"),
    "olmazor": ("olmazor", "олмазор", "алмазар"),
    "chilonzor": ("chilonzor", "чилонзор", "чиланзар"),
    "uchtepa": ("uchtepa", "учтепа"),
    "yakkasaroy": ("yakkasaroy", "яккасарой", "яккасарай"),
    "mirobod": ("mirobod", "миробод", "мирабад"),
    "yunusobod": ("yunusobod", "юнусобод", "юнусабад"),
    "mirzo_ulugbek": ("mirzo ulugbek", "mirzo-ulugbek", "мирзо улугбек", "мирзо-улугбек", "мирзо улуғбек"),
    "yashnobod": ("yashnobod", "яшнобод", "яшнабад"),
    "sergeli": ("sergeli", "сергели"),
    "bektemir": ("bektemir", "бектемир"),
    "yangihayot": ("yangihayot", "янгиҳаёт", "янгихаёт", "янгихаят"),
}

# Admin belgilagan narxlar (DEFAULT_FEES ustidan).
_overrides: dict[str, int] = {}

MAX_FEE = 1_000_000

DISTRICT_POLYGONS: dict[str, tuple[tuple[tuple[float, float], ...], ...]] = {
    # OSM relation 2439529
    'shayxontohur': (
        (
            (41.3282, 69.15986), (41.33138, 69.16542), (41.33057, 69.16754), (41.32806, 69.1676),
            (41.32651, 69.19394), (41.32461, 69.19294), (41.30302, 69.19371), (41.30057, 69.2019),
            (41.30103, 69.21902), (41.30228, 69.22309), (41.29959, 69.23157), (41.31194, 69.24144),
            (41.3111, 69.25997), (41.31236, 69.26324), (41.32584, 69.27077), (41.32894, 69.27095),
            (41.33011, 69.27287), (41.33353, 69.27294), (41.33734, 69.27491), (41.3441, 69.26298),
            (41.32583, 69.24521), (41.32556, 69.24133), (41.32863, 69.23925), (41.32927, 69.23589),
            (41.32517, 69.23185), (41.34033, 69.20511), (41.34522, 69.20705), (41.35012, 69.18699),
            (41.34837, 69.16504), (41.33692, 69.16399), (41.3282, 69.15986),
        ),
    ),
    # OSM relation 2441651
    'olmazor': (
        (
            (41.34837, 69.16504), (41.35014, 69.18734), (41.34823, 69.19761), (41.34522, 69.20705),
            (41.34033, 69.20511), (41.32517, 69.23185), (41.32927, 69.23589), (41.32863, 69.23925),
            (41.32556, 69.24133), (41.32583, 69.24521), (41.34044, 69.2604), (41.34609, 69.26435),
            (41.34793, 69.26134), (41.35565, 69.26962), (41.36314, 69.26148), (41.37806, 69.24112),
            (41.39509, 69.22798), (41.38737, 69.21574), (41.38697, 69.21172), (41.384, 69.21046),
            (41.36157, 69.17436), (41.35376, 69.1667), (41.34837, 69.16504),
        ),
    ),
    # OSM relation 2441810
    'chilonzor': (
        (
            (41.26098, 69.14889), (41.25021, 69.16349), (41.24031, 69.16707), (41.23661, 69.16542),
            (41.23453, 69.16935), (41.22919, 69.17359), (41.2271, 69.17383), (41.22519, 69.17205),
            (41.22257, 69.17446), (41.23629, 69.18806), (41.25306, 69.21533), (41.25563, 69.21393),
            (41.26236, 69.2182), (41.26474, 69.21838), (41.27566, 69.22598), (41.28125, 69.23454),
            (41.28614, 69.23507), (41.28839, 69.23752), (41.29194, 69.23777), (41.29514, 69.24153),
            (41.29736, 69.24205), (41.30226, 69.25234), (41.30507, 69.2535), (41.3111, 69.25997),
            (41.31194, 69.24144), (41.29959, 69.23157), (41.30228, 69.22309), (41.30103, 69.21902),
            (41.30057, 69.2019), (41.30302, 69.19371), (41.28092, 69.19452), (41.27875, 69.19791),
            (41.27671, 69.19595), (41.27152, 69.17731), (41.26882, 69.17225), (41.26983, 69.17118),
            (41.26778, 69.1678), (41.26878, 69.16419), (41.26447, 69.1583), (41.26098, 69.14889),
        ),
    ),
    # OSM relation 2434059
    'uchtepa': (
        (
            (41.26626, 69.1218), (41.269, 69.13149), (41.27525, 69.13988), (41.27786, 69.14102),
            (41.28122, 69.14653), (41.28096, 69.14755), (41.27658, 69.14646), (41.26485, 69.1471),
            (41.26098, 69.14889), (41.26447, 69.1583), (41.26878, 69.16419), (41.26778, 69.1678),
            (41.26983, 69.17118), (41.26882, 69.17225), (41.27152, 69.17731), (41.27671, 69.19595),
            (41.27875, 69.19791), (41.28092, 69.19452), (41.32461, 69.19294), (41.32651, 69.19394),
            (41.32806, 69.1676), (41.33057, 69.16754), (41.33138, 69.16542), (41.32804, 69.16038),
            (41.32741, 69.15505), (41.32519, 69.15354), (41.32159, 69.15429), (41.31377, 69.14826),
            (41.31355, 69.14659), (41.30816, 69.14909), (41.30511, 69.1485), (41.29493, 69.13845),
            (41.29241, 69.13826), (41.288, 69.13212), (41.28412, 69.13493), (41.28027, 69.13292),
            (41.27892, 69.13346), (41.27895, 69.13155), (41.27609, 69.12879), (41.27009, 69.1253),
            (41.26982, 69.12279), (41.26626, 69.1218),
        ),
    ),
    # OSM relation 2443769
    'yakkasaroy': (
        (
            (41.25563, 69.21393), (41.25306, 69.21533), (41.26201, 69.23441), (41.26725, 69.26144),
            (41.27027, 69.26613), (41.27785, 69.27302), (41.28437, 69.26467), (41.2856, 69.26636),
            (41.2874, 69.26574), (41.29263, 69.2714), (41.29546, 69.26877), (41.30223, 69.26634),
            (41.309, 69.26911), (41.3111, 69.25997), (41.30507, 69.2535), (41.30226, 69.25234),
            (41.29736, 69.24205), (41.29514, 69.24153), (41.29194, 69.23777), (41.28839, 69.23752),
            (41.28614, 69.23507), (41.28125, 69.23454), (41.27555, 69.22589), (41.26474, 69.21838),
            (41.26236, 69.2182), (41.25563, 69.21393),
        ),
    ),
    # OSM relation 2447634
    'mirobod': (
        (
            (41.26725, 69.26144), (41.27146, 69.28357), (41.27026, 69.28712), (41.26502, 69.2939),
            (41.26451, 69.29742), (41.26302, 69.29791), (41.26202, 69.30278), (41.26454, 69.30815),
            (41.26072, 69.31065), (41.25717, 69.30116), (41.25269, 69.30223), (41.24417, 69.30161),
            (41.24384, 69.31295), (41.23748, 69.32305), (41.241, 69.32913), (41.28747, 69.3029),
            (41.30994, 69.28083), (41.3124, 69.27051), (41.30937, 69.26759), (41.309, 69.26911),
            (41.30223, 69.26634), (41.29546, 69.26877), (41.29263, 69.2714), (41.2874, 69.26574),
            (41.2856, 69.26636), (41.28437, 69.26467), (41.27785, 69.27302), (41.27027, 69.26613),
            (41.26725, 69.26144),
        ),
    ),
    # OSM relation 2448072
    'yunusobod': (
        (
            (41.39509, 69.22798), (41.37806, 69.24112), (41.36314, 69.26148), (41.35565, 69.26962),
            (41.34793, 69.26134), (41.34609, 69.26435), (41.3441, 69.26298), (41.33734, 69.27491),
            (41.33353, 69.27294), (41.33011, 69.27287), (41.32894, 69.27095), (41.32584, 69.27077),
            (41.31353, 69.26416), (41.3111, 69.25997), (41.30937, 69.26759), (41.3124, 69.27051),
            (41.30994, 69.28083), (41.31507, 69.28069), (41.31437, 69.28266), (41.31817, 69.28604),
            (41.31807, 69.2914), (41.32263, 69.29173), (41.32249, 69.2934), (41.32559, 69.29466),
            (41.3261, 69.29783), (41.32773, 69.29816), (41.32948, 69.29645), (41.33168, 69.30165),
            (41.3334, 69.30023), (41.33618, 69.30254), (41.33699, 69.31091), (41.33189, 69.31323),
            (41.33274, 69.31548), (41.33532, 69.31715), (41.33855, 69.31567), (41.34095, 69.31866),
            (41.34314, 69.319), (41.34694, 69.32225), (41.34793, 69.32536), (41.35124, 69.32575),
            (41.35086, 69.33365), (41.35601, 69.34406), (41.37014, 69.32459), (41.38272, 69.31896),
            (41.3849, 69.3158), (41.3838, 69.28509), (41.38521, 69.28099), (41.39608, 69.26397),
            (41.39786, 69.25773), (41.39848, 69.23588), (41.39509, 69.22798),
        ),
    ),
    # OSM relation 5620904
    'mirzo_ulugbek': (
        (
            (41.31276, 69.28018), (41.31063, 69.28177), (41.30762, 69.29228), (41.307, 69.29525),
            (41.30757, 69.29893), (41.30966, 69.29849), (41.31256, 69.30173), (41.31274, 69.30766),
            (41.31892, 69.31096), (41.31557, 69.32021), (41.31449, 69.32874), (41.30621, 69.34057),
            (41.30954, 69.34365), (41.31564, 69.35465), (41.33036, 69.37539), (41.33746, 69.38093),
            (41.33846, 69.38612), (41.33769, 69.39747), (41.34222, 69.40789), (41.34777, 69.41115),
            (41.35566, 69.4108), (41.36377, 69.4046), (41.36302, 69.4016), (41.3649, 69.40101),
            (41.36599, 69.39886), (41.36432, 69.39589), (41.36622, 69.39099), (41.36134, 69.37542),
            (41.36238, 69.36325), (41.35579, 69.35676), (41.35476, 69.35396), (41.35601, 69.34406),
            (41.35086, 69.33365), (41.35124, 69.32575), (41.34793, 69.32536), (41.34694, 69.32225),
            (41.34314, 69.319), (41.34095, 69.31866), (41.33855, 69.31567), (41.33532, 69.31715),
            (41.33329, 69.31648), (41.33189, 69.31323), (41.33699, 69.31091), (41.33618, 69.30254),
            (41.3334, 69.30023), (41.33168, 69.30165), (41.32948, 69.29645), (41.32773, 69.29816),
            (41.3261, 69.29783), (41.32559, 69.29466), (41.32249, 69.2934), (41.32263, 69.29173),
            (41.31807, 69.2914), (41.31817, 69.28604), (41.31437, 69.28266), (41.31507, 69.28069),
            (41.31276, 69.28018),
        ),
        (
            (41.41303, 69.44084), (41.40683, 69.44355), (41.40026, 69.45015), (41.40138, 69.45803),
            (41.40662, 69.46954), (41.40935, 69.46439), (41.41261, 69.46994), (41.41343, 69.46932),
            (41.41429, 69.46838), (41.4119, 69.46453), (41.41575, 69.46446), (41.41816, 69.46295),
            (41.42223, 69.45541), (41.42249, 69.45027), (41.42086, 69.44589), (41.4173, 69.4419),
            (41.41303, 69.44084),
        ),
    ),
    # OSM relation 1751444
    'yashnobod': (
        (
            (41.3099, 69.28082), (41.28747, 69.3029), (41.2381, 69.33087), (41.24367, 69.33861),
            (41.24662, 69.34824), (41.2505, 69.35455), (41.2677, 69.36748), (41.27029, 69.37471),
            (41.27414, 69.37956), (41.27015, 69.37993), (41.26956, 69.38356), (41.27328, 69.38654),
            (41.30332, 69.42483), (41.30884, 69.43025), (41.3193, 69.44841), (41.32828, 69.45782),
            (41.33496, 69.46822), (41.33808, 69.47158), (41.3449, 69.47402), (41.34704, 69.47714),
            (41.34912, 69.47424), (41.34563, 69.46147), (41.34222, 69.40789), (41.33732, 69.39479),
            (41.33846, 69.38612), (41.33756, 69.38116), (41.33036, 69.37539), (41.31564, 69.35465),
            (41.30954, 69.34365), (41.30621, 69.34057), (41.31449, 69.32874), (41.31557, 69.32021),
            (41.31892, 69.31096), (41.31274, 69.30766), (41.31256, 69.30173), (41.30966, 69.29849),
            (41.30757, 69.29893), (41.30711, 69.29423), (41.31107, 69.28155), (41.3099, 69.28082),
        ),
    ),
    # OSM relation 2447546
    'sergeli': (
        (
            (41.24073, 69.19495), (41.20513, 69.22011), (41.21546, 69.24501), (41.19883, 69.24803),
            (41.19274, 69.25434), (41.19808, 69.2614), (41.20519, 69.27612), (41.21531, 69.28686),
            (41.22066, 69.28966), (41.22508, 69.29848), (41.22621, 69.29769), (41.22742, 69.30288),
            (41.22863, 69.30223), (41.23007, 69.30799), (41.23191, 69.30829), (41.23289, 69.31216),
            (41.2372, 69.31736), (41.23783, 69.32123), (41.24384, 69.31295), (41.24417, 69.30161),
            (41.25269, 69.30223), (41.25717, 69.30116), (41.26072, 69.31065), (41.26446, 69.30829),
            (41.26202, 69.30278), (41.26302, 69.29791), (41.26451, 69.29742), (41.26555, 69.29292),
            (41.27081, 69.28618), (41.27148, 69.28271), (41.26201, 69.23441), (41.25333, 69.21583),
            (41.24073, 69.19495),
        ),
    ),
    # OSM relation 2447560
    'bektemir': (
        (
            (41.20519, 69.27612), (41.19735, 69.2862), (41.19437, 69.28833), (41.19126, 69.29263),
            (41.18995, 69.29701), (41.18262, 69.30735), (41.2125, 69.34671), (41.24306, 69.3929),
            (41.24531, 69.39334), (41.24771, 69.39208), (41.26201, 69.37441), (41.26819, 69.37941),
            (41.27414, 69.37956), (41.27029, 69.37471), (41.26696, 69.36641), (41.25206, 69.35609),
            (41.24898, 69.35256), (41.24376, 69.33879), (41.2381, 69.33087), (41.241, 69.32913),
            (41.23748, 69.32305), (41.2372, 69.31736), (41.23289, 69.31216), (41.23191, 69.30829),
            (41.23007, 69.30799), (41.22621, 69.29769), (41.22508, 69.29848), (41.22066, 69.28966),
            (41.21531, 69.28686), (41.20519, 69.27612),
        ),
    ),
    # OSM relation 12030887
    'yangihayot': (
        (
            (41.22167, 69.17395), (41.22133, 69.1755), (41.21881, 69.17456), (41.21765, 69.17639),
            (41.21906, 69.17779), (41.21807, 69.1797), (41.21907, 69.1806), (41.21682, 69.18382),
            (41.21455, 69.18154), (41.21197, 69.18513), (41.21037, 69.18524), (41.2067, 69.18238),
            (41.20486, 69.18585), (41.20068, 69.18498), (41.1962, 69.18639), (41.17887, 69.20188),
            (41.17472, 69.20798), (41.16716, 69.23113), (41.16568, 69.23829), (41.16408, 69.27683),
            (41.16612, 69.28247), (41.18262, 69.30735), (41.18995, 69.29701), (41.19126, 69.29263),
            (41.19437, 69.28833), (41.19735, 69.2862), (41.20519, 69.27612), (41.19808, 69.2614),
            (41.19274, 69.25434), (41.19883, 69.24803), (41.21546, 69.24501), (41.20513, 69.22011),
            (41.24073, 69.19495), (41.23629, 69.18806), (41.22167, 69.17395),
        ),
    ),
}


def _inside_ring(lat: float, lng: float, ring) -> bool:
    inside = False
    n = len(ring)
    for i in range(n):
        y1, x1 = ring[i]
        y2, x2 = ring[(i + 1) % n]
        if (y1 > lat) != (y2 > lat):
            if lng < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
                inside = not inside
    return inside


def _norm(text: str) -> str:
    return re.sub(r"[ʻʼ'`‘’]", "", (text or "").lower())


def district_by_pin(lat, lng) -> str | None:
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        return None
    for key, rings in DISTRICT_POLYGONS.items():
        if any(_inside_ring(lat, lng, ring) for ring in rings):
            return key
    return None


def district_by_text(address: str | None) -> str | None:
    text = _norm(address or "")
    if not text:
        return None
    for key, words in KEYWORDS.items():
        if any(_norm(w) in text for w in words):
            return key
    return None


def district_of(lat=None, lng=None, address: str | None = None) -> str | None:
    """Tuman kaliti yoki None. Pin bo'lsa — faqat pin (matndagi «Chilonzor
    ko'chasi» boshqa tumanda bo'lishi mumkin); pin yo'q bo'lsa — manzil matni."""
    try:
        has_pin = lat is not None and lng is not None and (float(lat), float(lng)) != (0.0, 0.0)
    except (TypeError, ValueError):
        has_pin = False
    if has_pin:
        return district_by_pin(lat, lng)
    return district_by_text(address)


def fee_of(key: str | None) -> int:
    key = key if key in NAMES else OTHER
    return int(_overrides.get(key, DEFAULT_FEES[key]))


def fees() -> dict[str, int]:
    return {key: fee_of(key) for key in NAMES}


def base_fee(lat=None, lng=None, address: str | None = None) -> int:
    """Ketoshop kuryerining asosiy narxi shu manzil uchun (bepul chegara va
    shahardan tashqaridagi km haqi — delivery_fee_for'da)."""
    return fee_of(district_of(lat, lng, address))


def min_fee() -> int:
    return min(fees().values())


def name(key: str | None, lang: str = "uz") -> str:
    names = NAMES.get(key if key in NAMES else OTHER)
    return names[2] if lang == "ru" else names[1] if lang == "uz_cyr" else names[0]


def district_label(key: str | None, lang: str = "uz") -> str:
    """«Chilonzor tumani» / «Чиланзарский р-н» uchun oddiy shakl; noma'lum — ""."""
    if key not in NAMES or key == OTHER:
        return ""
    if lang == "ru":
        return f"{name(key, lang)} р-н"
    return f"{name(key, lang)} {'тумани' if lang == 'uz_cyr' else 'tumani'}"


REASON = {
    "uz": "🌨⛽ Narx ob-havo va yoqilg'i narxi sababli",
    "uz_cyr": "🌨⛽ Нарх об-ҳаво ва ёқилғи нархи сабабли",
    "ru": "🌨⛽ Цена — из-за погоды и стоимости топлива",
}


def reason_text(lang: str = "uz") -> str:
    return REASON.get(lang, REASON["uz"])


def note_text(lat=None, lng=None, address: str | None = None, lang: str = "uz") -> str:
    """Narx satri ostidagi izoh: «📍 Chilonzor tumani · 🌨⛽ Narx ob-havo ...»."""
    label = district_label(district_of(lat, lng, address), lang)
    return (f"📍 {label} · " if label else "") + reason_text(lang)


def table_text(lang: str = "uz") -> str:
    """Adminlar va AI uchun: tumanlar narxi, arzonidan boshlab."""
    som = lambda v: f"{int(v):,}".replace(",", " ")
    rows = sorted(fees().items(), key=lambda kv: (kv[0] == OTHER, kv[1], name(kv[0], lang)))
    return "\n".join(f"• {name(k, lang)} — {som(v)}" for k, v in rows)


def grouped_text() -> str:
    """AI uchun qisqa: «30 000 — Shayxontohur, Olmazor, Chilonzor; 35 000 — ...»."""
    som = lambda v: f"{int(v):,}".replace(",", " ")
    groups: dict[int, list[str]] = {}
    for key, fee in fees().items():
        if key != OTHER:
            groups.setdefault(fee, []).append(name(key))
    parts = [f"{som(fee)} so'm — {', '.join(names)}" for fee, names in sorted(groups.items())]
    return "; ".join(parts) + f"; boshqa joylar — {som(fee_of(OTHER))} so'm"


def terms_text(lang: str = "uz") -> str:
    """«🚚 Yetkazib berish shartlari» uchun: eng ko'p tumanli narx — «boshqa
    tumanlar», qolganlari nomma-nom; oxirida sabab. Har qator \\n bilan tugaydi."""
    som = lambda v: f"{int(v):,}".replace(",", " ")
    cur = "сум" if lang == "ru" else "so'm"
    groups: dict[int, list[str]] = {}
    for key, fee in fees().items():
        if key != OTHER:
            groups.setdefault(fee, []).append(key)
    rest_fee = max(groups, key=lambda f: (len(groups[f]), f))
    lines = []
    for fee in sorted(groups):
        if fee == rest_fee:
            continue
        names = ", ".join(name(k, "ru" if lang == "ru" else "uz") for k in groups[fee])
        lines.append(f"   – {names} — <b>{som(fee)} {cur}</b>\n")
    rest = "остальные районы" if lang == "ru" else "boshqa tumanlar"
    lines.append(f"   – {rest} — <b>{som(rest_fee)} {cur}</b>\n")
    lines.append(f"   {reason_text('ru' if lang == 'ru' else 'uz')}\n")
    text = "".join(lines)
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        text = lat_to_cyr(text)
    return text


# ─────────────────────────────── saqlash ────────────────────────────────────

async def ensure_table() -> None:
    import database
    async with database.pool.acquire() as conn:
        await conn.execute(
            """CREATE TABLE IF NOT EXISTS district_fees (
                   district TEXT PRIMARY KEY,
                   fee INTEGER NOT NULL,
                   updated_by BIGINT,
                   updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())""")


async def load() -> dict[str, int]:
    """Ishga tushishda: admin narxlarini xotiraga. Xato bo'lsa — standart narxlar."""
    try:
        await ensure_table()
        import database
        async with database.pool.acquire() as conn:
            rows = await conn.fetch("SELECT district, fee FROM district_fees")
        _overrides.clear()
        _overrides.update({r["district"]: int(r["fee"]) for r in rows if r["district"] in NAMES})
    except Exception:
        logger.exception("district_fees: could not load overrides — using defaults")
    return fees()


async def set_fee(key: str, fee: int, by: int | None = None) -> None:
    if key not in NAMES:
        raise ValueError("unknown district")
    fee = int(fee)
    if not 0 <= fee <= MAX_FEE:
        raise ValueError("fee out of range")
    await ensure_table()
    import database
    async with database.pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO district_fees (district, fee, updated_by, updated_at) VALUES ($1, $2, $3, NOW())
               ON CONFLICT (district) DO UPDATE SET fee = EXCLUDED.fee,
                   updated_by = EXCLUDED.updated_by, updated_at = NOW()""",
            key, fee, by)
    _overrides[key] = fee


async def reset_all() -> None:
    """Hammasini egasining 12.12 narxlariga qaytarish."""
    await ensure_table()
    import database
    async with database.pool.acquire() as conn:
        await conn.execute("DELETE FROM district_fees")
    _overrides.clear()


def parse_fee(text: str) -> int | None:
    """«30000», «30 000», «30.000», «30k», «30 ming» → 30000; noto'g'ri — None."""
    t = (text or "").strip().lower().replace("so'm", "").replace("сум", "").replace("сўм", "")
    mult = 1
    if re.search(r"(k|к|ming|минг|тыс)\.?\s*$", t):
        mult = 1000
        t = re.sub(r"(k|к|ming|минг|тыс)\.?\s*$", "", t)
    digits = re.sub(r"[\s.,_']", "", t)
    if not digits.isdigit():
        return None
    fee = int(digits) * mult
    return fee if 0 <= fee <= MAX_FEE else None
