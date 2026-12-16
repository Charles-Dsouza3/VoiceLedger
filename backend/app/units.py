"""Spoken units (bori, peti, dozen, kg...) and sizes (5kg, पांच किलो) -> catalogue units. Code only, no AI."""
import re
from fractions import Fraction

from .flags import Flag
from .numbers import parse_number

_UNIT_WORDS = {
    "bag": "bag bags bori bora bhori bohri sack sacks बोरी भोरी बोरा बैग",
    "box": "box boxes peti petti carton cartons dabba बॉक्स बक्सा पेटी कार्टन डिब्बा",
    "pkt": "packet packets pkt pkts pack packs paket पैकेट पकेट पैक",
    "btl": "bottle bottles btl botal बोतल बॉटल",
    "jar": "jar jars जार",
    "pcs": "piece pieces pcs pc nag नग पीस",
    "roll": "roll rolls रोल",
    "ream": "ream reams rim रिम",
    "dozen": "dozen dozens darjan dojan दर्जन डज़न डजन",
    "kg": "kg kgs kilo kilos kilogram kilograms किलो",
}
_UNIT_CLASS = {w: cls for cls, words in _UNIT_WORDS.items() for w in words.split()}

_SIZE_UNITS = {
    "kg": ("mass", 1000), "kgs": ("mass", 1000), "kilo": ("mass", 1000), "kilos": ("mass", 1000),
    "kilogram": ("mass", 1000), "किलो": ("mass", 1000),
    "g": ("mass", 1), "gm": ("mass", 1), "gms": ("mass", 1), "gram": ("mass", 1),
    "grams": ("mass", 1), "ग्राम": ("mass", 1),
    "l": ("volume", 1000), "ltr": ("volume", 1000), "litre": ("volume", 1000),
    "liter": ("volume", 1000), "litres": ("volume", 1000), "liters": ("volume", 1000),
    "लीटर": ("volume", 1000),
    "ml": ("volume", 1), "मिली": ("volume", 1),
}
_PRODUCT_SIZE = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g|l|ml)\b", re.I)


def unit_class(unit: str | None) -> str | None:
    if not unit:
        return None
    return _UNIT_CLASS.get(unit.strip().lower().strip(".,"))


def catalogue_class(unit: str) -> str:
    return "pkt" if unit == "pack" else unit  # "pack" and "pkt" are the same thing


def product_size(name: str) -> tuple[str, Fraction] | None:
    """'Basmati Rice 5kg' -> ('mass', Fraction(5000)) (grams)."""
    m = _PRODUCT_SIZE.search(name)
    if not m:
        return None
    kind, factor = _SIZE_UNITS[m.group(2).lower()]
    return kind, Fraction(m.group(1)) * factor


def parse_size_text(text: str | None) -> tuple[str, Fraction] | None:
    """'5kg' / 'पांच किलो' / '1 litre' -> (kind, base amount). Unclear -> None."""
    if not text:
        return None
    tokens = re.findall(r"\d+(?:\.\d+)?|[a-z]+|[\u0900-\u097f]+", text.lower().replace("\u0901", "\u0902"))
    for i, tok in enumerate(tokens):
        if tok in _SIZE_UNITS and i > 0:
            kind, factor = _SIZE_UNITS[tok]
            prev = tokens[i - 1]
            number = Fraction(prev) if re.fullmatch(r"\d+(?:\.\d+)?", prev) else parse_number(prev)
            if number is None:
                return None
            return kind, Fraction(number) * factor
    return None


def _fmt(amount: Fraction, kind: str) -> str:
    if kind == "mass":
        return f"{float(amount) / 1000:g} kg" if amount >= 1000 else f"{float(amount):g} g"
    return f"{float(amount) / 1000:g} L" if amount >= 1000 else f"{float(amount):g} ml"


def check_size(size_text: str | None, product_name: str) -> Flag | None:
    said, has = parse_size_text(size_text), product_size(product_name)
    if said and has and said[0] == has[0] and said[1] != has[1]:
        return Flag("yellow", "SIZE_MISMATCH",
                    f"Customer said {_fmt(said[1], said[0])} but the catalogue item is '{product_name}'.")
    return None


def convert_quantity(quantity: int, spoken_unit: str | None, product_name: str, product_unit: str):
    """Spoken quantity -> quantity in the catalogue's selling unit. Returns (quantity, [Flag])."""
    flags: list[Flag] = []
    if not spoken_unit:
        return quantity, flags
    cls = unit_class(spoken_unit)
    target = catalogue_class(product_unit)
    if cls is None:
        flags.append(Flag("yellow", "UNIT_UNRECOGNIZED",
                          f"Unit '{spoken_unit}' not recognised; treated as {quantity} x {product_unit}. Please check."))
        return quantity, flags
    if cls == target:
        return quantity, flags
    if cls == "dozen":
        total = quantity * 12
        flags.append(Flag("yellow", "DOZEN_CONVERTED",
                          f"{quantity} dozen = {total} x {product_unit} ('{product_name}'). Please confirm."))
        return total, flags
    if cls == "kg":
        size = product_size(product_name)
        if size and size[0] == "mass":
            packs = Fraction(quantity * 1000) / size[1]
            if packs.denominator == 1:
                flags.append(Flag("yellow", "KG_CONVERTED",
                                  f"{quantity} kg = {int(packs)} x {product_unit} ('{product_name}'). Please confirm."))
                return int(packs), flags
            flags.append(Flag("red", "KG_NOT_DIVISIBLE",
                              f"{quantity} kg does not divide into '{product_name}' packs."))
            return quantity, flags
    flags.append(Flag("yellow", "UNIT_MISMATCH",
                      f"Customer said '{spoken_unit}' but '{product_name}' is sold per {product_unit}. "
                      f"Quantity kept as {quantity} x {product_unit}. Please confirm."))
    return quantity, flags
