"""
Address Master boards (5063711037, 5090777446, 5099246179, 5094089644): fills a row's address columns
from the HERE Geocoding API. Ported from the old app's main.py; the rules are
unchanged.

Three run modes, chosen by the route the block calls (router.py):
  "address" - Full Address changed: geocode it and fill Address Line 1, Postcode
              and every other field. Full Address itself is never overwritten.
  "fields"  - Address Line 1 or Postcode changed: geocode those two, check HERE
              agrees on the postcode, then refresh the other fields and Full
              Address. Address Line 1 and Postcode themselves are never overwritten.
  auto      - no mode: a column ID in the payload decides, else what is filled.

Synchronous (urllib, as before); the router runs it in a worker thread.
"""
import logging
import threading
import time

from . import here
from .boards import REQUIRED_FIELDS, address_trigger_ids, field_trigger_ids, get_board_config
from .countries import alpha3_for
from .monday import get_column_value, get_item_data, make_location_value, update_item
from .payload import extract_changed_column_ids, extract_ids_from_payload, normalize_action_payload, normalize_id

log = logging.getLogger("address_validator")

# key -> accepted names. MONDAY_SIGNING_SECRET is checked by app/core/security.py for every feature.
REQUIRED_SETTINGS = {
    "HERE_API_KEY": ("HERE_API_KEY",),
}

# Output fields written in each mode (keys of the board's column map). A key the
# board doesn't map (address_line_2, country_flag on most boards) is skipped.
ADDRESS_MODE_FIELDS = ["address_line_1", "address_line_2", "postcode", "city", "district", "state", "country",
                       "country_flag", "latitude", "longitude"]
FIELDS_MODE_FIELDS = ["address_line_2", "city", "district", "state", "country", "country_flag",
                      "latitude", "longitude", "full_address"]

# Written only while the column is empty, so a hand-typed value (c/o, Etage) is kept.
FILL_IF_EMPTY_FIELDS = {"address_line_2"}


def _payload(item_id, mode, **fields):
    """The log line's payload on the Developer Center's Logs page."""
    return {"payload": {"item_id": str(item_id), "mode": mode, **fields}}


# ---------- loop guard ----------
# The app writes to trigger columns (mode "address" writes Address Line 1 and
# Postcode; mode "fields" writes Full Address), and monday fires the automation
# again for those writes. monday's action block doesn't say which column changed,
# so after each write we remember the item's trigger-column values and ignore an
# event when none of them has changed since. Writes are also diff-only, so even if
# this memory is lost (restart, second instance) the echo run finds nothing to
# change and the chain stops.
SELF_WRITE_TTL_S = 2 * 60
recent_writes = {}  # item_id -> {"values": {column_id: value}, "at": monotonic seconds}
_recent_writes_lock = threading.Lock()


def trigger_columns(cols):
    return [c for c in (cols["full_address"], cols["address_line_1"], cols["postcode"]) if c]


def remember_writes(item, cols, updates):
    values = {}
    for column_id in trigger_columns(cols):
        written = updates.get(column_id)
        values[column_id] = written if isinstance(written, str) else get_column_value(item["column_values"], column_id)
    with _recent_writes_lock:
        recent_writes[str(item["id"])] = {"values": values, "at": time.monotonic()}


def is_echo(item, cols):
    item_id = str(item["id"])
    with _recent_writes_lock:
        entry = recent_writes.get(item_id)
        if not entry:
            return False
        if time.monotonic() - entry["at"] > SELF_WRITE_TTL_S:
            del recent_writes[item_id]
            return False
    return all(entry["values"].get(c) == get_column_value(item["column_values"], c) for c in trigger_columns(cols))


# ---------- helpers ----------

def get_missing_fields(addr):
    return [
        field["label"] for field in REQUIRED_FIELDS
        if not (addr or {}).get(field["key"]) or str(addr[field["key"]]).strip() == ""
    ]


def compose_full_address(addr):
    """Same order as the client sheet: street, postcode, city, district, state, country."""
    parts = [(addr.get(k) or "").strip() for k in ("address_line_1", "postcode", "city", "district", "state", "country")]
    return ", ".join(p for p in parts if p)


def here_summary(response):
    """The parts of HERE's answer worth reading: its address, match type, position and score.
    Leaves out the bulky rest (mapView, access points, per-field scores)."""
    top = ((response or {}).get("items") or [{}])[0]
    address = top.get("address") or {}
    keep = ("street", "houseNumber", "postalCode", "district", "city", "county", "state", "countryCode")
    return {
        "label": address.get("label"),
        "resultType": top.get("resultType"),
        "houseNumberType": top.get("houseNumberType"),
        **{k: address[k] for k in keep if address.get(k)},
        "position": top.get("position"),
        "queryScore": (top.get("scoring") or {}).get("queryScore"),
    }


def log_here_result(item, mode, addr):
    """What HERE answered, before any check or change - to see why a run ended as it did."""
    log.info(f'Item {item["id"]} [{mode}]: HERE found "{addr.get("label")}" '
             f'(postcode {addr.get("postcode") or "none"}; {addr.get("note")})',
             extra=_payload(item["id"], mode, here=here_summary(addr.get("here_response"))))


def apply_user_house_number(item, mode, addr, user_line):
    """
    Put the user's house number ("10-12", "12a") into HERE's result when HERE's single
    number is part of it, so Address Line 1, Full Address and the location pin keep it.
    """
    line = here.keep_house_number(user_line, addr.get("street"), addr.get("house_number"))
    if line:
        here_line = addr["address_line_1"]
        label = addr.get("label") or ""
        if here_line and label.startswith(here_line):
            addr["label"] = line + label[len(here_line):]  # "Jean-Vogel-Straße 10, 44625 Herne, …" → "… 10-12, …"
        addr["address_line_1"] = line
        log.info(f'Item {item["id"]} [{mode}]: kept house number "{line}" (HERE has "{here_line}")',
                 extra=_payload(item["id"], mode, here_line=here_line, kept_line=line))


def resolve_mode(changed_ids, item, cols, forced_mode=None):
    """Decide which mode this event is. Returns None to skip.

    forced_mode comes from the route the automation block calls (/address-validator/fill
    or /address-validator/validate), since monday's action block payload has no column ID.
    """
    if forced_mode:
        return forced_mode
    if cols["full_address"] in changed_ids:
        return "address"
    if cols["address_line_1"] in changed_ids or cols["postcode"] in changed_ids:
        return "fields"
    if changed_ids:
        return None  # a trigger column, but not on this item's board

    # No column ID and no mode in the route (the auto route): go by what's filled.
    values = item["column_values"]
    has_fields = get_column_value(values, cols["address_line_1"]) and get_column_value(values, cols["postcode"])
    if has_fields:
        return "fields"
    if get_column_value(values, cols["full_address"]):
        return "address"
    return "fields"  # nothing filled — ends as Stuck with a clear reason


def build_updates(item, board, addr, field_keys, is_complete):
    """Build a diff-only column update: unchanged values are left out."""
    cols = board["columns"]
    updates = {}

    for key in field_keys:
        column_id = cols.get(key)
        value = addr.get(key)
        if not column_id or not value:
            continue
        current = get_column_value(item["column_values"], column_id)
        # A country column reads back as its name ("Germany"), not the value written.
        shown = value.get("countryName") if isinstance(value, dict) else value
        if current == shown or (key in FILL_IF_EMPTY_FIELDS and current):
            continue
        updates[column_id] = value

    if cols.get("location") and updates:
        location = make_location_value(addr, addr.get("label") or compose_full_address(addr))
        if location:
            updates[cols["location"]] = location

    # A board without an address status column (status None) gets no Done/Stuck.
    label = board["labels"]["done"] if is_complete else board["labels"]["stuck"]
    if cols.get("status") and get_column_value(item["column_values"], cols["status"]) != label:
        updates[cols["status"]] = {"label": label}

    return updates


def write_updates(item, board_id, board, updates, token):
    if not updates:
        return []
    remember_writes(item, board["columns"], updates)  # before the write: monday may fire the echo before we get the response
    update_item(board_id, item["id"], updates, token)
    return list(updates)


def mark_stuck(item, board_id, board, reason, mode, token):
    log.info(f"Item {item['id']} [{mode}]: Stuck — {reason}",
             extra=_payload(item["id"], mode, board_id=str(board_id), is_complete=False, reason=reason))
    written = write_updates(item, board_id, board, build_updates(item, board, {}, [], False), token)
    return {"itemId": str(item["id"]), "mode": mode, "isComplete": False, "reason": reason, "written": written}


def finish(item, board_id, board, addr, field_keys, mode, token):
    missing = get_missing_fields(addr)
    is_complete = not missing
    updates = build_updates(item, board, addr, field_keys, is_complete)
    written = write_updates(item, board_id, board, updates, token)

    status = "Complete" if is_complete else f"Stuck — missing: {', '.join(missing)}"
    log.info(f"Item {item['id']} [{mode}]: {status} ({addr.get('note')}; {len(written)} column(s) written)",
             extra=_payload(item["id"], mode, board_id=str(board_id), is_complete=is_complete,
                            missing=missing, written=written))
    return {"itemId": str(item["id"]), "mode": mode, "isComplete": is_complete, "missing": missing,
            "geo": addr, "written": written}


# ---------- the two modes ----------

def process_from_address(item, board_id, board, token):
    """Mode "address": Full Address → fill everything else."""
    cols = board["columns"]
    full_address = get_column_value(item["column_values"], cols["full_address"])
    if not full_address:
        return mark_stuck(item, board_id, board, "Full Address is empty", "address", token)

    parsed = here.parse_full_address(full_address)
    in_cc = f" in {parsed['cc']}" if parsed["cc"] else ""
    log.info(f"Item {item['id']} [address]: HERE query \"{parsed['query']}\"{in_cc}",
             extra=_payload(item["id"], "address", query=parsed["query"], country_code=parsed["cc"]))

    addr = here.geocode(parsed["query"], parsed["cc"])
    if not addr:
        return mark_stuck(item, board_id, board, f'HERE found no match for "{full_address}"', "address", token)
    log_here_result(item, "address", addr)

    if parsed["postcode"] and not here.postcodes_match(parsed["postcode"], addr["postcode"]):
        return mark_stuck(
            item, board_id, board,
            f"Postcode mismatch — Full Address has {parsed['postcode']} but HERE says "
            f"{addr['postcode'] or 'none'} ({addr['label']})",
            "address", token)

    apply_user_house_number(item, "address", addr, parsed["street"])
    return finish(item, board_id, board, addr, ADDRESS_MODE_FIELDS, "address", token)


def search_country(item, cols):
    """
    The country HERE searches in (alpha-3), from the row as it stands: the Land text
    column, else the country flag column (a moved lead often has only the flag, and a
    board may have no Land text column). "" searches worldwide.
    """
    values = item["column_values"]
    cc = here.country_code_for(get_column_value(values, cols.get("country")))
    if not cc and cols.get("country_flag"):
        cc = alpha3_for(get_column_value(values, cols["country_flag"]))
    return cc


def process_from_fields(item, board_id, board, token):
    """Mode "fields": Address Line 1 + Postcode → refresh everything else."""
    cols = board["columns"]
    address_line_1 = get_column_value(item["column_values"], cols["address_line_1"])
    postcode = get_column_value(item["column_values"], cols["postcode"])

    if not address_line_1 or not postcode:
        return mark_stuck(item, board_id, board, "Address Line 1 or Postcode is empty", "fields", token)

    cc = search_country(item, cols)
    query = f"{address_line_1}, {postcode}"
    in_cc = f" in {cc}" if cc else ""
    log.info(f"Item {item['id']} [fields]: HERE query \"{query}\"{in_cc}",
             extra=_payload(item["id"], "fields", query=query, country_code=cc))

    addr = here.geocode(query, cc)
    if not addr:
        return mark_stuck(item, board_id, board, f'HERE found no match for "{query}"', "fields", token)
    log_here_result(item, "fields", addr)

    if not here.postcodes_match(postcode, addr["postcode"]):
        return mark_stuck(
            item, board_id, board,
            f"Postcode mismatch — you entered {postcode} but HERE says {addr['postcode'] or 'none'} ({addr['label']})",
            "fields", token)

    apply_user_house_number(item, "fields", addr, address_line_1)
    addr["full_address"] = compose_full_address(addr)
    return finish(item, board_id, board, addr, FIELDS_MODE_FIELDS, "fields", token)


# ---------- entry point ----------

def action(payload, mode=None, token=None):
    """
    One automation run. `payload` is the request body as monday sent it, `mode`
    the one the route fixes ("address", "fields" or None for auto), `token` the
    monday API token (router.py: MONDAY_API_TOKEN, else the JWT's shortLivedToken).
    Raises on HERE / monday errors; the router turns them into monday's error format.
    """
    payload = normalize_action_payload(payload)
    if not token:
        raise RuntimeError("Missing monday API token. Set MONDAY_API_TOKEN or send a shortLivedToken.")

    changed = extract_changed_column_ids(payload)
    if changed and not any(c in [*address_trigger_ids(), *field_trigger_ids()] for c in changed):
        return {"success": True, "skipped": True, "reason": f"Column {', '.join(changed)} is not a trigger column."}

    ids = extract_ids_from_payload(payload)
    item_id = ids["itemId"]
    if not item_id:
        return {"success": False, "skipped": True, "reason": "No item ID in payload. Use an item-scoped trigger."}

    item = get_item_data(item_id, token)
    if not item:
        raise RuntimeError(f"Item {item_id} not found.")

    board_id = normalize_id((item.get("board") or {}).get("id") or ids["boardId"])
    board = get_board_config(board_id)

    mode = resolve_mode(changed, item, board["columns"], mode)
    if not mode:
        return {"success": True, "skipped": True,
                "reason": f"Column {', '.join(changed)} does not belong to board {board_id}."}

    if is_echo(item, board["columns"]):
        log.info(f"Item {item['id']} [{mode}]: ignoring — no address input changed since this app's last write.",
                 extra=_payload(item["id"], mode, board_id=str(board_id), skipped=True))
        return {"success": True, "skipped": True, "reason": "Change was written by this app."}

    if mode == "address":
        result = process_from_address(item, board_id, board, token)
    else:
        result = process_from_fields(item, board_id, board, token)

    return {"success": True, "boardId": board_id, **result}
