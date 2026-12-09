# HERE Geocoding — a port of the here() provider in the old app's here.py.
import json
import math
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from decimal import ROUND_HALF_UP, Decimal

from app.core.config import setting

from .countries import country_value

HERE_GEOCODE_URL = "https://geocode.search.hereapi.com/v1/geocode"

COUNTRY_CODES = {
    "deutschland": "DEU", "germany": "DEU", "niederlande": "NLD", "netherlands": "NLD",
    "nederland": "NLD", "luxemburg": "LUX", "luxembourg": "LUX", "österreich": "AUT",
    "austria": "AUT", "schweiz": "CHE", "belgien": "BEL", "frankreich": "FRA",
}

# HERE returns German state names with lang=de; the client sheet uses these English ones.
STATE_EN = {
    "Bayern": "Bavaria", "Sachsen": "Saxony", "Nordrhein-Westfalen": "North Rhine-Westphalia",
    "Niedersachsen": "Lower Saxony", "Hessen": "Hesse", "Rheinland-Pfalz": "Rhineland-Palatinate",
    "Sachsen-Anhalt": "Saxony-Anhalt", "Thüringen": "Thuringia",
    "Baden-Württemberg": "Baden-Württemberg", "Berlin": "Berlin", "Brandenburg": "Brandenburg",
    "Bremen": "Bremen", "Hamburg": "Hamburg", "Mecklenburg-Vorpommern": "Mecklenburg-Vorpommern",
    "Saarland": "Saarland", "Schleswig-Holstein": "Schleswig-Holstein",
}
STATE_DE = {en: de for de, en in STATE_EN.items()}  # "North Rhine-Westphalia" -> "Nordrhein-Westfalen"

# DE/AT/CH/BE/LU (4–5 digits) or NL ("6442" / "6442 PB").
POSTCODE_RE = re.compile(r"[0-9]{4,5}|[0-9]{4}\s?[A-Za-z]{2}")

# The house number at the end of a street line, as typed: "10", "12a", "10-12", "15–17",
# "10 - 12", "3/5", "10/1". Groups: first number, its letter, separator, second number.
HOUSE_NUMBER_RE = re.compile(r"(?<![\w-])(\d+)\s*([A-Za-z])?(?:\s*([-–—/])\s*(\d+)\s*[A-Za-z]?)?\s*$")

# A wider range than this ("10-500") is treated as a typo: HERE's number is used, as before.
MAX_HOUSE_NUMBER_RANGE = 20


def country_code_for(country_name):
    return COUNTRY_CODES.get(str(country_name or "").strip().lower(), "")


def state_name(state, language):
    """A German state in the board's language: "de" -> "Nordrhein-Westfalen", "en" ->
    "North Rhine-Westphalia". Accepts either spelling; anything else is returned as is."""
    state = str(state or "").strip()
    if language == "de":
        return STATE_DE.get(state, state)
    return STATE_EN.get(state, state)


def _norm_place(s):
    """'Göppingen' -> 'goppingen', 'Weiden i.d. OPf.' -> 'weiden i d opf': case, accents, ß and punctuation ignored."""
    s = unicodedata.normalize("NFKD", str(s or "").replace("ß", "ss"))
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    return " ".join(re.sub(r"[^0-9a-z]+", " ", s).split())


def cities_match(user_city, *here_names):
    """
    Does HERE's place agree with the City a person typed? True when one of HERE's names
    (its city, or its district/Ortsteil) equals the typed City, or one contains the other
    as whole words ("Weiden" / "Weiden in der Oberpfalz", "Porcari (Lucca)" / "Porcari").
    No typed City: nothing to disagree with.
    """
    user = _norm_place(user_city)
    if not user:
        return True
    for name in here_names:
        here = _norm_place(name)
        if here and (here == user or f" {here} " in f" {user} " or f" {user} " in f" {here} "):
            return True
    return False


def coord(v):
    if v is None or v == "" or isinstance(v, bool):
        return ""
    try:
        n = float(v)
    except (TypeError, ValueError):
        return ""
    if not math.isfinite(n):
        return ""
    # Half away from zero on the exact value, like JavaScript's toFixed(4).
    return str(Decimal(n).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def parse_full_address(text):
    """Turn a Full Address into a HERE query.

    The client sheet format 'street, [house], postcode, city, district, state, country'
    is parsed like here.py does, so HERE gets a clean 'street, postcode city' query.
    Anything else is sent to HERE as free text.

    `street` is the street line as the user typed it (free text: the part before the
    first comma), so their house number can be kept (keep_house_number).

    `parts` is what the user typed, per column, when the text has the board's format
    (street, postcode, city, province, state, country); None for free text.
    """
    raw = str(text or "").strip()
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    cc = country_code_for(parts[-1] if parts else "")

    if len(parts) >= 6 and POSTCODE_RE.fullmatch(parts[-5]):
        postcode = parts[-5]
        city = parts[-4]
        street = " ".join(parts[:-5])  # 'Urmonderbaan, 22' -> 'Urmonderbaan 22'

        # Dutch postcode split: '6442' + 'Pb Brunssum' -> '6442 PB' + 'Brunssum'
        m = re.fullmatch(r"([A-Za-z]{2})\s+(.+)", city)
        if cc == "NLD" and re.fullmatch(r"[0-9]{4}", postcode) and m:
            postcode = f"{postcode} {m.group(1).upper()}"
            city = m.group(2)
        typed = {"address_line_1": street, "postcode": postcode, "city": city,
                 "district": parts[-3], "state": parts[-2], "country": parts[-1]}
        return {"query": f"{street}, {postcode} {city}", "postcode": postcode, "cc": cc, "street": street,
                "parts": typed}

    return {"query": raw, "postcode": "", "cc": cc, "street": parts[0] if parts else "", "parts": None}


def _norm_house_number(s):
    return re.sub(r"\s+", "", str(s or "")).replace("–", "-").replace("—", "-").lower()


def keep_house_number(user_line, here_street, here_number):
    """
    HERE knows single buildings only: for "Jean-Vogel-Straße 10-12" it answers 10, and
    for "Hauptstraße 12a" it may answer 12. Writing HERE's line would cut a correct
    address, so the user's house number is kept when HERE's number is part of it.

    Returns HERE's street + the user's house number, or None to use HERE's line as
    before: a plain number ("20" when HERE says 10), a range HERE's number is not in,
    a range wider than MAX_HOUSE_NUMBER_RANGE, no house number typed, or the same
    number HERE has. A house number never makes an item Stuck. The same number in another
    letter case ("30a", HERE "30A") keeps the user's spelling.
    """
    m = HOUSE_NUMBER_RE.search(str(user_line or ""))
    if not m or not here_street:
        return None
    first, letter, separator, second = m.groups()
    user_number = m.group(0).strip()
    if _norm_house_number(user_number) == _norm_house_number(here_number):
        if user_number != here_number and user_number.casefold() == str(here_number or "").casefold():
            return f"{here_street} {user_number}"
        return None
    if not separator and not letter:
        return None  # a plain number: HERE decides, as before

    first = int(first)
    if separator and second is not None:
        second = int(second)
        if separator == "/" and second <= first:
            numbers = {first}  # "10/1": building 1 of number 10, not a range
        elif 0 < second - first <= MAX_HOUSE_NUMBER_RANGE:
            numbers = set(range(first, second + 1))
        else:
            return None  # "10-500", "12-10": not a believable range
    else:
        numbers = {first}  # "12a"

    here_digits = re.match(r"\d+", str(here_number or ""))
    if here_digits is None or int(here_digits.group()) in numbers:
        return f"{here_street} {user_number}"
    return None  # HERE found another building: its answer is used, as before


def postcodes_match(user_postcode, here_postcode):
    """Postcodes match when equal ignoring spaces/case. A Dutch 4-digit postcode also
    matches HERE's full form ('6442' vs '6442 PB')."""
    def norm(s):
        return re.sub(r"\s+", "", str(s or "")).upper()

    u = norm(user_postcode)
    h = norm(here_postcode)
    if not u or not h:
        return False
    return u == h or bool(re.fullmatch(r"[0-9]{4}", u) and re.fullmatch(u + r"[A-Z]{2}", h))


def _score(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def map_here_item(item):
    """Map a HERE result item to the board's fields (same mapping as here.py)."""
    ad = item.get("address") or {}
    pos = item.get("position") or {}
    scoring = item.get("scoring") or {}
    return {
        "address_line_1": " ".join(p for p in (ad.get("street"), ad.get("houseNumber")) if p),
        "street":    ad.get("street") or "",       # the two parts of address_line_1, for keep_house_number
        "house_number": ad.get("houseNumber") or "",
        "locality":  ad.get("district") or "",     # Ortsteil, for cities_match only. Never written:
                                                    # Address Line 2 is BC "Address 2", not a district.
        "postcode":  ad.get("postalCode") or "",
        "city":      ad.get("city") or "",
        "district":  ad.get("county") or "",
        "state":     STATE_EN.get(ad.get("state")) or ad.get("state") or "",
        "state_de":  ad.get("state") or "",        # HERE's own (lang=de) name; service.localize picks per board
        "country":   ad.get("countryName") or "",
        "country_code": ad.get("countryCode") or "",
        "country_flag": country_value(ad.get("countryCode")),  # monday country column; only boards that map it
        "latitude":  coord(pos.get("lat")),
        "longitude": coord(pos.get("lng")),
        "label":     ad.get("label") or "",
        "note": f"{item.get('resultType') or ''} {item.get('houseNumberType') or ''}, "
                f"score {_score(scoring.get('queryScore'))}".strip(),
    }


def geocode(query, country_code=None):
    """Returns the mapped top result, or None when HERE finds nothing.

    Raises on HTTP errors (bad key, quota, outage) so they surface as real errors
    instead of being mistaken for a bad address.
    """
    api_key = setting("HERE_API_KEY")
    if not api_key:
        raise RuntimeError("Missing HERE API key. Set HERE_API_KEY env var.")

    params = {"q": query, "limit": "1", "lang": "de", "apiKey": api_key}
    if country_code:
        params["in"] = f"countryCode:{country_code}"

    url = f"{HERE_GEOCODE_URL}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=10) as res:
            data = json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HERE API error: HTTP {err.code} {body[:200]}") from None

    items = data.get("items") or []
    if not items:
        return None
    addr = map_here_item(items[0])
    addr["here_response"] = data  # HERE's whole answer, for the log (service.log_here_result); never written
    return addr
