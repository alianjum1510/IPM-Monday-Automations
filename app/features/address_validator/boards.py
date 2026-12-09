# Per-board column IDs, status labels and rules. monday regenerates column IDs when a
# board is duplicated, so each board needs its own mapping.
#
# Rules (defaults in RULE_DEFAULTS):
#   state_language   "de" writes "Nordrhein-Westfalen", "en" writes "North Rhine-Westphalia".
#   country_language Land text column: "de" writes HERE's "Deutschland", "en" writes "Germany".
#   user_values_win  True: a value a person typed is never replaced. HERE only fills empty
#                    columns, supplies Lat/Lng/pin/flag, and a HERE answer whose city differs
#                    from the typed City is rejected (Stuck). Complete Address is rebuilt from
#                    the row's own columns, and only when it no longer matches Address Line 1 /
#                    Postcode. A Complete Address typed in the board's format sets the columns.
#                    False: the original behaviour - HERE's answer refreshes the columns.
#   fill_province    False: HERE never fills Province (HERE has only "Solingen", the board wants
#                    "Kreisfreie Stadt Solingen"; a wrong format would go to BC).
#
# Address Line 2 (text_mkw9et45 on the sandbox/vendor boards) is not mapped on purpose: it is
# BC's "Address 2" (c/o, floor), and HERE has nothing for it.
#
# The old app read COLUMN_*_ID, DONE_STATUS_LABEL, STUCK_STATUS_LABEL and
# DEFAULT_BOARD_ID at import time. Here they carry an ADDRESS_ prefix (the
# deployment is shared: DEFAULT_BOARD_ID is another feature's name) and are
# read when a request runs, so settings from monday-code are seen.
from app.core.config import setting

# The original board's overrides, as (column key, setting name, default).
ORIGINAL_BOARD_COLUMNS = (
    ("full_address",   "ADDRESS_COLUMN_FULL_ADDRESS_ID",   "text_mkw9pw3m"),     # Vollständige Adresse (legal)
    ("address_line_1", "ADDRESS_COLUMN_ADDRESS_LINE_1_ID", "text_mkw9v8an"),     # Adresszeile 1 (Legal)
    ("postcode",       "ADDRESS_COLUMN_POSTCODE_ID",       "text_mkxqtbr0"),     # Postleitzahl (legal)
    ("city",           "ADDRESS_COLUMN_CITY_ID",           "text_mkyw1a7a"),     # Ort
    ("district",       "ADDRESS_COLUMN_DISTRICT_ID",       "text_mkx4mpvc"),     # Landkreis / Kreis (legal)
    ("state",          "ADDRESS_COLUMN_STATE_ID",          "text_mkx5m5c3"),     # Bundesland (legal)
    ("country",        "ADDRESS_COLUMN_COUNTRY_ID",        "text_mkywm44h"),     # Land
    ("latitude",       "ADDRESS_COLUMN_LATITUDE_ID",       "numeric_mkw9x7h5"),  # Breitengrad (legal)
    ("longitude",      "ADDRESS_COLUMN_LONGITUDE_ID",      "numeric_mkw94cck"),  # Längengrad (legal)
    ("location",       "ADDRESS_COLUMN_LOCATION_ID",       None),                # Location (set via env on monday)
    ("status",         "ADDRESS_COLUMN_STATUS_ID",         "color_mm0851fj"),    # Match Zipcode
)

# Every setting this module reads - loaded at startup (Feature.optional_settings).
SETTINGS = (
    *(name for _, name, _ in ORIGINAL_BOARD_COLUMNS),
    "ADDRESS_DONE_STATUS_LABEL",
    "ADDRESS_STUCK_STATUS_LABEL",
    "ADDRESS_DEFAULT_BOARD_ID",
)


RULE_DEFAULTS = {
    "state_language": "en",
    "country_language": "de",
    "user_values_win": False,
    "fill_province": True,
}

# The vendor/BC boards (and their dev copy): people type the addresses, the validator must not
# rewrite them (Kapil's report, 09.12.2026).
VENDOR_RULES = {
    "state_language": "de",
    "user_values_win": True,
    "fill_province": False,
}


def boards():
    return {name: {**RULE_DEFAULTS, **config} for name, config in _boards().items()}


def _boards():
    return {
        # Address Master Board (original). IDs can be overridden with the ADDRESS_COLUMN_*
        # settings; the live app sets the location column's id.
        "5063711037": {
            "columns": {key: setting(name) or default for key, name, default in ORIGINAL_BOARD_COLUMNS},
            "labels": {
                "done":  setting("ADDRESS_DONE_STATUS_LABEL", default="Done"),
                "stuck": setting("ADDRESS_STUCK_STATUS_LABEL", default="Stuck"),
            },
            # Kapil's rules here too (09.12.2026). Its states are German ("Sachsen-Anhalt",
            # "Nordrhein-Westfalen"); its Province holds HERE-style short names, so an empty
            # one is still filled (a filled one is never overwritten).
            **VENDOR_RULES,
            "fill_province": True,
        },
        # Address Master Board (replica)
        "5090777446": {
            "columns": {
                "full_address":   "text_mkzzbqtq",    # Vollständige Adresse          — TRIGGER (mode "address")
                "address_line_1": "text_mkzzhve4",    # Adresszeile 1                 — TRIGGER (mode "fields")
                "postcode":       "text_mkzzxn2",     # Postcode                      — TRIGGER (mode "fields")
                "city":           "text_mkzza1ky",    # Ort
                "district":       "text_mm00ck6x",    # Landkreis / Kreis
                "state":          "text_mm00gat6",    # Bundesland
                "country":        "text_mm002s0c",    # Land
                "latitude":       "text_mm00sfst",    # Breitengrad
                "longitude":      "text_mm00m1qf",    # Längengrad
                "location":       "location_mm4s5wm1",
                "status":         "color_mm00ymfp",   # Address Check
            },
            "labels": {"done": "Complete", "stuck": "Stuck"},
            # Kapil's rules here too (09.12.2026), in this board's own format: English states
            # ("Saxony", "Thuringia") and HERE-style short Province names.
            **VENDOR_RULES,
            "state_language": "en",
            "fill_province": True,
        },
        # ✅ (Dev) Sandbox Address Master Board. Duplicated from the original, so it kept
        # its column IDs; only the location column is new.
        "5099246179": {
            "columns": {
                "full_address":   "text_mkw9pw3m",    # ✅Vollständige Adresse (legal) — TRIGGER (mode "address")
                "address_line_1": "text_mkw9v8an",    # ✅Adresszeile 1 (Legal)        — TRIGGER (mode "fields")
                "postcode":       "text_mkxqtbr0",    # ✅Postleitzahl (legal)         — TRIGGER (mode "fields")
                "city":           "text_mkyw1a7a",    # ✅Ort
                "district":       "text_mkx4mpvc",    # ✅Landkreis / Kreis (legal)
                "state":          "text_mkx5m5c3",    # ✅Bundesland (legal)
                # Land (text, text_mkywm44h) was deleted from this board on 2026-11-24: writing it
                # made monday reject the whole update. The country goes to the flag column only.
                "country":        None,
                "country_flag":   "country_mm2ghytw", # ✅Land (country column, flag)
                "latitude":       "numeric_mkw9x7h5", # ✅Breitengrad (legal)
                "longitude":      "numeric_mkw94cck", # ✅Längengrad (legal)
                "location":       "location_mm8m8p0w",
                "status":         "color_mm0851fj",   # Match Zipcode
            },
            "labels": {"done": "Done", "stuck": "Stuck"},
            **VENDOR_RULES,
        },
        # ✅Sandbox Address Master Board (English columns). Same IDs as the original except
        # location. Its color_mm0851fj is "Get Sales Area" (one label, "Fetch Sales Area",
        # used by another automation), so this board has no address status column.
        "5094089644": {
            "columns": {
                "full_address":   "text_mkw9pw3m",    # ✅Complete Address — TRIGGER (mode "address")
                "address_line_1": "text_mkw9v8an",    # ✅Address Line 1   — TRIGGER (mode "fields")
                "postcode":       "text_mkxqtbr0",    # ✅Postcode (text)  — TRIGGER (mode "fields")
                "city":           "text_mkyw1a7a",    # ✅City
                "district":       "text_mkx4mpvc",    # ✅Province
                "state":          "text_mkx5m5c3",    # ✅State
                "country":        "text_mkywm44h",    # Land (text)
                "country_flag":   "country_mm2ghytw", # ✅Country (country column, flag)
                "latitude":       "numeric_mkw9x7h5", # ✅Latitude
                "longitude":      "numeric_mkw94cck", # ✅Longitude
                "location":       "location_mm4sptqw",
                "status":         None,
            },
            "labels": {"done": "Done", "stuck": "Stuck"},
            **VENDOR_RULES,
            "country_language": "en",                 # its Land text column holds "Germany"
        },
        # Vendors' Leads - Address Master Board (Dev Sandbox). Same address column IDs as
        # the original; its own flag and location columns. No Land text column and no
        # address status column (so no Done/Stuck is written).
        "5108088472": {
            "columns": {
                "full_address":   "text_mkw9pw3m",    # ✅Vollständige Adresse — TRIGGER (mode "address")
                "address_line_1": "text_mkw9v8an",    # ✅Adresszeile 1        — TRIGGER (mode "fields")
                "postcode":       "text_mkxqtbr0",    # ✅Postleitzahl         — TRIGGER (mode "fields")
                "city":           "text_mkyw1a7a",    # ✅Ort
                "district":       "text_mkx4mpvc",    # ✅Landkreis
                "state":          "text_mkx5m5c3",    # ✅Bundesland
                "country":        None,               # no Land text column on this board
                "country_flag":   "country_mm2gpw2y", # ✅Land (country column, flag)
                "latitude":       "numeric_mkw9x7h5", # ✅Breitengrad
                "longitude":      "numeric_mkw94cck", # ✅Längengrad
                "location":       "location_mm2mvwzr",
                "status":         None,
            },
            "labels": {"done": "Done", "stuck": "Stuck"},
            **VENDOR_RULES,
        },
        # 📍Address Master Board (Production Environment workspace), a copy of the ✅Sandbox
        # Address Master Board 5094089644: same column IDs and location column, and the same
        # automations (Complete Address / Address Line 1 / Postcode changed, item created).
        # color_mm0851fj is "Get Sales Area" here too, so no address status column. Without this
        # entry the board fell back to 5063711037's mapping and the old overwrite behaviour.
        "5109622287": {
            "columns": {
                "full_address":   "text_mkw9pw3m",    # ✅Complete Address✅ — TRIGGER
                "address_line_1": "text_mkw9v8an",    # ✅Address Line 1     — TRIGGER
                "postcode":       "text_mkxqtbr0",    # ✅Postcode (text)    — TRIGGER
                "city":           "text_mkyw1a7a",    # ✅City
                "district":       "text_mkx4mpvc",    # ✅Province
                "state":          "text_mkx5m5c3",    # ✅State
                "country":        "text_mkywm44h",    # Land (text)
                "country_flag":   "country_mm2ghytw", # ✅Country (country column, flag)
                "latitude":       "numeric_mkw9x7h5", # ✅Latitude
                "longitude":      "numeric_mkw94cck", # ✅Longitude
                "location":       "location_mm4sptqw",
                "status":         None,
            },
            "labels": {"done": "Done", "stuck": "Stuck"},
            **VENDOR_RULES,
            "country_language": "en",                 # same as the sandbox: Land holds "Germany"
        },
    }


def default_board_id():
    """Board used when an item's board isn't in the map."""
    return setting("ADDRESS_DEFAULT_BOARD_ID", default="5063711037")


def get_board_config(board_id):
    all_boards = boards()
    return all_boards.get(str(board_id)) or all_boards[default_board_id()]


# Column IDs are globally unique in monday, so these lists can span boards.
def address_trigger_ids():
    return [b["columns"]["full_address"] for b in boards().values()]


def field_trigger_ids():
    return [
        col for b in boards().values()
        for col in (b["columns"]["address_line_1"], b["columns"]["postcode"])
    ]


# Fields that must be filled for the status to be Done/Complete.
REQUIRED_FIELDS = [
    {"key": "address_line_1", "label": "Adresszeile 1"},
    {"key": "postcode",       "label": "Postcode"},
    {"key": "city",           "label": "Ort"},
    {"key": "country",        "label": "Land"},
]
