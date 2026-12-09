"""
Kapil's report on the ✅Sandbox Address Master Board 5094089644 (09.12.2026), case for case,
with the rows as he entered them and HERE's real answers (checked against live HERE on 09.12).

  1  wrong city              - Validate asked HERE without the City: "Zillenhardtstraße 46, 73037"
                               → Eschenbach. Now the City is in the query, and a HERE answer in
                               another city is rejected.
  2  district in Line 2      - Address Line 2 (BC "Address 2") is never written.
  3  English state           - the board's language (German here).
  4  Province shortened      - never overwritten; on this board HERE never fills it.
  5  Complete Address format - built from the row's own columns, only when it no longer matches
                               Address Line 1 / Postcode; "30a" stays "30a".
  7  changes go to BC        - a fully typed row gets only Lat/Lng/pin written.
  9  Complete Address stuck  - a corrected Complete Address sets the columns and stays.
 10  outside Germany         - untouched, as before.
"""
import threading

import pytest

from app.features.address_validator import here, service
from app.features.address_validator.boards import boards

from . import conftest
from .conftest import HERE_STIEBLING, TOKEN

VENDORS = "5094089644"
V = boards()[VENDORS]["columns"]
REPLICA = "5090777446"
R = boards()[REPLICA]["columns"]
LINE_2 = "text_mkw9et45"
USER_KEYS = ("full_address", "address_line_1", "postcode", "city", "district", "state", "country")
DERIVED = {V["latitude"], V["longitude"], V["location"]}


def here_hit(street, number, postcode, city, district, county, state, lat, lng, score=1.0):
    label = f"{street} {number}, {postcode} {city}, Deutschland"
    return {
        "title": label, "resultType": "houseNumber", "houseNumberType": "PA",
        "address": {"label": label, "countryCode": "DEU", "countryName": "Deutschland", "state": state,
                    "county": county, "city": city, "district": district, "street": street,
                    "postalCode": postcode, "houseNumber": number},
        "position": {"lat": lat, "lng": lng},
        "scoring": {"queryScore": score},
    }


# HERE's answers, 09.12.2026 (lang=de, in=countryCode:DEU).
EVB_WITH_CITY = here_hit("Zillenhardtstraße", "46", "73037", "Göppingen", "Eschenbach", "Göppingen",
                         "Baden-Württemberg", 48.66672, 9.68231)
EVB_WITHOUT_CITY = here_hit("Zillenhardtstraße", "46", "73037", "Eschenbach", "Eschenbach", "Göppingen",
                            "Baden-Württemberg", 48.66672, 9.68231)
GEBAUER = here_hit("Obere Dammstraße", "8", "42653", "Solingen", "Solingen", "Solingen",
                   "Nordrhein-Westfalen", 51.18104, 7.07953, 0.92)
DEUTSCHE_POST = here_hit("Franz-Zebisch-Straße", "15", "92637", "Weiden in der Oberpfalz", "Brandweiher",
                         "Weiden in der Oberpfalz", "Bayern", 49.68061, 12.07372)
OHA = here_hit("Paul-Klinger-Straße", "1", "45127", "Essen", "Westviertel", "Essen",
               "Nordrhein-Westfalen", 51.45683, 6.99903)
PRUEFWERK = here_hit("Katharinenstraße", "30A", "20457", "Hamburg", "Altstadt", "Hamburg",
                     "Hamburg", 53.54541, 9.99253)

# Fake HERE: the first key found in the (lower-case) query wins, so the specific key comes first.
HERE_ANSWERS = {
    "73037 göppingen": EVB_WITH_CITY,
    "zillenhardt": EVB_WITHOUT_CITY,
    "dammstraße": GEBAUER,
    "zebisch": DEUTSCHE_POST,
    "klinger": OHA,
    "katharinen": PRUEFWERK,
    "jean-vogel": HERE_STIEBLING,
}

# The rows as Kapil entered them on 09.12 (activity log).
ROWS = {
    "EVB": ("Zillenhardtstraße 46", "73037", "Göppingen", "Landkreis Göppingen", "Baden-Württemberg"),
    "Gebauer": ("Obere Dammstraße 8-10", "42653", "Solingen", "Kreisfreie Stadt Solingen", "Nordrhein-Westfalen"),
    "Deutsche Post": ("Franz-Zebisch-Straße 15", "92637", "Weiden in der Oberpfalz", "Kreisfreie Stadt Weiden",
                      "Bayern"),
    "O H A": ("Paul-Klinger-Straße 1", "45127", "Essen", "Kreisfreie Stadt Essen", "Nordrhein-Westfalen"),
    "Prüfwerk": ("Katharinenstraße 30a", "20457", "Hamburg", "Kreisfreie Stadt Hamburg", "Hamburg"),
}


def kapil_row(line_1, postcode, city, province, state):
    return {
        V["full_address"]: f"{line_1}, {postcode}, {city}, {province}, {state}, Deutschland",
        V["address_line_1"]: line_1, V["postcode"]: postcode, V["city"]: city,
        V["district"]: province, V["state"]: state, V["country"]: "Germany", V["country_flag"]: "Germany",
    }


@pytest.fixture
def here_answers(board, monkeypatch):
    monkeypatch.setattr(conftest, "HERE_RESULTS", dict(HERE_ANSWERS))
    return board


def run(board, mode, board_id=VENDORS):
    return service.action(board.block_payload(board_id), mode, TOKEN)


def user_values(board):
    return {key: board.text(V[key]) for key in USER_KEYS}


def written_columns(board):
    return {column for m in board.mutations for column in m}


# ---------- 1-5, 7: a row Kapil typed in full is left as he typed it ----------

@pytest.mark.parametrize("name", ROWS)
@pytest.mark.parametrize("mode", ["fields", "address"])
def test_a_fully_typed_row_keeps_every_typed_value(here_answers, name, mode):
    board = here_answers
    board.new_item(kapil_row(*ROWS[name]), VENDORS)
    typed = user_values(board)

    r = run(board, mode)

    assert r["isComplete"] is True, r.get("reason")
    assert user_values(board) == typed, "City, Province, State, Land and Complete Address are his"
    assert written_columns(board) <= DERIVED, "only Lat/Lng/pin - nothing a BC webhook carries"
    assert LINE_2 not in written_columns(board)


def test_evb_validate_asks_here_with_the_city(here_answers):
    board = here_answers
    board.new_item(kapil_row(*ROWS["EVB"]), VENDORS)
    run(board, "fields")

    assert board.here_queries[0]["q"] == "Zillenhardtstraße 46, 73037 Göppingen"
    assert board.text(V["city"]) == "Göppingen"


# ---------- 1: a HERE answer in another city is rejected ----------

@pytest.mark.parametrize("mode", ["fields", "address"])
def test_here_in_another_city_writes_nothing(board, monkeypatch, mode):
    monkeypatch.setattr(conftest, "HERE_RESULTS", {"zillenhardt": EVB_WITHOUT_CITY})
    board.new_item(kapil_row(*ROWS["EVB"]), VENDORS)
    typed = user_values(board)

    r = run(board, mode)

    assert r["isComplete"] is False
    assert r["reason"].startswith("City mismatch — the row has Göppingen but HERE says Eschenbach")
    assert board.mutations == [], "no status column on this board: nothing at all is written"
    assert user_values(board) == typed


def test_city_mismatch_is_stuck_on_a_board_with_a_status_column(board, monkeypatch):
    dev = "5099246179"
    d = boards()[dev]["columns"]
    monkeypatch.setattr(conftest, "HERE_RESULTS", {"zillenhardt": EVB_WITHOUT_CITY})
    board.new_item({d["address_line_1"]: "Zillenhardtstraße 46", d["postcode"]: "73037", d["city"]: "Göppingen"}, dev)

    r = run(board, "fields", dev)

    assert "City mismatch" in r["reason"]
    assert board.mutations == [{d["status"]: {"label": "Stuck"}}]


# ---------- 3, 4: empty columns are filled in the board's own format ----------

def test_empty_state_and_land_are_filled_in_the_boards_language_province_stays_empty(here_answers):
    board = here_answers
    board.new_item({V["address_line_1"]: "Paul-Klinger-Straße 1", V["postcode"]: "45127", V["city"]: "Essen"},
                   VENDORS)
    run(board, "fields")

    assert board.text(V["state"]) == "Nordrhein-Westfalen"
    assert board.text(V["country"]) == "Germany", "this board's Land column says Germany, not Deutschland"
    assert board.text(V["district"]) == "", "HERE has only 'Essen'; the board wants 'Kreisfreie Stadt Essen'"
    assert board.text(V["full_address"]) == "Paul-Klinger-Straße 1, 45127, Essen, Nordrhein-Westfalen, Deutschland"


def test_the_replica_board_keeps_english_states_and_heres_province(board):
    board.new_item({R["full_address"]: conftest.FULL}, REPLICA)
    run(board, "address", REPLICA)

    assert board.text(R["state"]) == "North Rhine-Westphalia"
    assert board.text(R["district"]) == "Leverkusen"


# ---------- 5: Complete Address ----------

def test_a_complete_address_that_lost_the_range_is_rebuilt_from_the_row(here_answers):
    """Reifen Stiebling: Complete Address still has '10' from the run on 2 Dec, Line 1 says 10-12."""
    board = here_answers
    board.new_item({
        V["full_address"]: "Jean-Vogel-Straße 10, 44625, Herne, Herne, North Rhine-Westphalia, Deutschland",
        V["address_line_1"]: "Jean-Vogel-Straße 10-12", V["postcode"]: "44625", V["city"]: "Herne",
        V["district"]: "Kreisfreie Stadt Herne", V["state"]: "Nordrhein-Westfalen", V["country"]: "Germany",
    }, VENDORS)
    run(board, "fields")

    assert board.text(V["full_address"]) == \
        "Jean-Vogel-Straße 10-12, 44625, Herne, Kreisfreie Stadt Herne, Nordrhein-Westfalen, Deutschland"


def test_the_users_house_number_spelling_is_kept():
    assert here.keep_house_number("Katharinenstraße 30a", "Katharinenstraße", "30A") == "Katharinenstraße 30a"


def test_30a_stays_30a_on_a_board_that_refreshes_from_here(here_answers):
    board = here_answers
    board.new_item({R["address_line_1"]: "Katharinenstraße 30a", R["postcode"]: "20457"}, REPLICA)
    run(board, "fields", REPLICA)

    assert board.text(R["full_address"]).startswith("Katharinenstraße 30a, 20457, Hamburg")


@pytest.mark.parametrize("full, line_1, postcode, current", [
    ("Obere Dammstraße 8-10, 42653, Solingen, X, Y, Deutschland", "Obere Dammstraße 8-10", "42653", True),
    ("obere dammstraße 8-10 42653 Solingen", "Obere Dammstraße 8-10", "42653", True),
    ("Urmonderbaan, 22, 6167, Rd Sittard-Geleen", "Urmonderbaan 22", "6167 RD", True),  # NL sheet's split postcode
    ("Jean-Vogel-Straße 10, 44625, Herne", "Jean-Vogel-Straße 10-12", "44625", False),
    ("Jean-Vogel-Straße 10-12, 44625, Herne", "Jean-Vogel-Straße 10", "44625", False),
    ("Borsigstraße 15, 51381, Leverkusen", "Borsigstraße 15", "99999", False),
    ("1st Floor, The Liffey Trust Centre, 117-126 Sheriff Street Upper, D01 YC43, Dublin 1, Irland",
     "1st Floor, The Liffey Trust Centre, 117-126 Sheriff Street Upper", "D01 YC43", True),
    ("", "Borsigstraße 15", "51381", False),
])
def test_when_complete_address_still_matches_the_row(full, line_1, postcode, current):
    assert service.full_address_is_current(full, line_1, postcode) is current


# ---------- 9: correcting Complete Address corrects the row, and stays ----------

def test_a_corrected_complete_address_sets_the_columns_and_the_chain_ends(here_answers):
    board = here_answers
    board.new_item({  # what the old code left on EVB on 09.12, before Kapil's manual fixes
        V["full_address"]: "Zillenhardtstraße 46, 73037, Eschenbach, Göppingen, Baden-Württemberg, Deutschland",
        V["address_line_1"]: "Zillenhardtstraße 46", V["postcode"]: "73037", V["city"]: "Eschenbach",
        V["district"]: "Göppingen", V["state"]: "Baden-Württemberg", V["country"]: "Germany",
    }, VENDORS)

    corrected = "Zillenhardtstraße 46, 73037, Göppingen, Landkreis Göppingen, Baden-Württemberg, Deutschland"
    board.set_text(V["full_address"], corrected)
    run(board, "address")

    assert board.text(V["city"]) == "Göppingen"
    assert board.text(V["district"]) == "Landkreis Göppingen"
    assert board.text(V["full_address"]) == corrected

    # monday fires the other blocks; even on a fresh instance (no loop-guard memory) nothing changes
    service.recent_writes.clear()
    assert run(board, "fields")["written"] == []
    service.recent_writes.clear()
    assert run(board, "address")["written"] == []
    assert board.text(V["full_address"]) == corrected


def test_an_english_state_typed_in_complete_address_goes_into_state_in_german(here_answers):
    board = here_answers
    board.new_item({V["full_address"]:
                    "Paul-Klinger-Straße 1, 45127, Essen, Kreisfreie Stadt Essen, North Rhine-Westphalia, Deutschland"},
                   VENDORS)
    run(board, "address")

    assert board.text(V["state"]) == "Nordrhein-Westfalen"
    assert board.text(V["district"]) == "Kreisfreie Stadt Essen"
    assert board.text(V["address_line_1"]) == "Paul-Klinger-Straße 1"


# ---------- 10: outside Germany, as before ----------

def test_an_irish_row_is_left_alone(here_answers):
    board = here_answers
    line_1 = "1st Floor, The Liffey Trust Centre, 117-126 Sheriff Street Upper"
    board.new_item({V["full_address"]: f"{line_1}, D01 YC43, Dublin 1, Irland", V["address_line_1"]: line_1,
                    V["postcode"]: "D01 YC43", V["city"]: "Dublin 1", V["country"]: "Ireland",
                    V["country_flag"]: "Ireland"}, VENDORS)
    for mode in ("fields", "address"):
        run(board, mode)

    assert board.mutations == []


def test_a_near_match_abroad_with_another_postcode_changes_nothing(board, monkeypatch):
    """Live HERE (09.12) puts OpenAI's free-text address at the Liffey Trust, Eircode D01 C838;
    the row says D01 YC43. Full Address has no postcode HERE can check, so the row's is used."""
    liffey = here_hit("Sheriff Street Upper", "117-126", "D01 C838", "Dublin", "", "Grafschaft Dublin", "",
                      53.3512, -6.2446, 0.76)
    liffey["address"].update(countryCode="IRL", countryName="Irland")
    monkeypatch.setattr(conftest, "HERE_RESULTS", {"liffey": liffey})
    line_1 = "1st Floor, The Liffey Trust Centre, 117-126 Sheriff Street Upper"
    board.new_item({V["full_address"]: f"{line_1}, D01 YC43, Dublin 1, Irland", V["address_line_1"]: line_1,
                    V["postcode"]: "D01 YC43", V["city"]: "Dublin 1", V["country"]: "Ireland"}, VENDORS)

    r = run(board, "address")

    assert r["reason"].startswith("Postcode mismatch — the row has D01 YC43 but HERE says D01 C838")
    assert board.mutations == []


# ---------- a pasted address starts three runs at once ----------

def test_runs_for_one_item_take_turns(here_answers, monkeypatch):
    board = here_answers
    board.new_item(kapil_row(*ROWS["Gebauer"]), VENDORS)
    typed = user_values(board)

    active, most, lock = [0], [0], threading.Lock()
    run_for_item = service.run_for_item

    def counted(*args):
        with lock:
            active[0] += 1
            most[0] = max(most[0], active[0])
        try:
            threading.Event().wait(0.02)  # long enough for the others to arrive
            return run_for_item(*args)
        finally:
            with lock:
                active[0] -= 1

    monkeypatch.setattr(service, "run_for_item", counted)
    threads = [threading.Thread(target=run, args=(board, mode)) for mode in ("address", "fields", "fields")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert most[0] == 1
    assert service._item_locks == {}
    assert user_values(board) == typed


# ---------- helpers ----------

@pytest.mark.parametrize("user_city, here_names, match", [
    ("Göppingen", ("Göppingen", "Eschenbach"), True),
    ("Göppingen", ("Eschenbach", "Eschenbach"), False),
    ("goppingen", ("Göppingen",), True),
    ("Weiden", ("Weiden in der Oberpfalz",), True),
    ("Porcari (Lucca)", ("Porcari",), True),
    ("Frankfurt am Main", ("Frankfurt",), True),
    ("Essen", ("Essen-Mitte",), True),
    ("Herne", ("Hernes",), False),
    ("", ("Anywhere",), True),
])
def test_cities_match(user_city, here_names, match):
    assert here.cities_match(user_city, *here_names) is match


@pytest.mark.parametrize("state, language, expected", [
    ("Nordrhein-Westfalen", "de", "Nordrhein-Westfalen"),
    ("North Rhine-Westphalia", "de", "Nordrhein-Westfalen"),
    ("Bavaria", "de", "Bayern"),
    ("Bayern", "en", "Bavaria"),
    ("Hamburg", "de", "Hamburg"),
    ("Toscana", "de", "Toscana"),
])
def test_state_name(state, language, expected):
    assert here.state_name(state, language) == expected


# ---------- the production copy 5109622287 behaves like the sandbox ----------

PRODUCTION = "5109622287"


def test_production_board_has_the_sandbox_columns_and_rules():
    """📍Address Master Board (Production Environment) is a copy of the sandbox: same column IDs,
    same rules. It used to fall back to 5063711037's mapping (English state, overwrite)."""
    sandbox, production = boards()[VENDORS], boards()[PRODUCTION]
    assert production == sandbox


@pytest.mark.parametrize("name", ROWS)
def test_production_board_keeps_a_fully_typed_row(here_answers, name):
    board = here_answers
    board.new_item(kapil_row(*ROWS[name]), PRODUCTION)
    typed = user_values(board)

    r = run(board, "fields", PRODUCTION)

    assert r["isComplete"] is True, r.get("reason")
    assert user_values(board) == typed
    assert written_columns(board) <= DERIVED


def test_production_board_fills_an_empty_state_in_german(here_answers):
    board = here_answers
    board.new_item({V["address_line_1"]: "Paul-Klinger-Straße 1", V["postcode"]: "45127", V["city"]: "Essen"},
                   PRODUCTION)
    run(board, "fields", PRODUCTION)

    assert board.text(V["state"]) == "Nordrhein-Westfalen"
    assert board.text(V["country"]) == "Germany"
    assert board.text(V["district"]) == ""
    assert LINE_2 not in written_columns(board)


# ---------- the two original boards follow the same rule, in their own format ----------

@pytest.mark.parametrize("board_id, state", [("5063711037", "Nordrhein-Westfalen"), ("5090777446", "North Rhine-Westphalia")])
def test_original_boards_keep_typed_values_and_fill_empty_ones_in_their_format(here_answers, board_id, state):
    board = here_answers
    cols = boards()[board_id]["columns"]
    board.new_item({cols["address_line_1"]: "Paul-Klinger-Straße 1", cols["postcode"]: "45127",
                    cols["city"]: "Essen", cols["district"]: "Kreisfreie Stadt Essen"}, board_id)
    run(board, "fields", board_id)

    assert board.text(cols["district"]) == "Kreisfreie Stadt Essen", "a typed Province is never replaced"
    assert board.text(cols["state"]) == state, "an empty State is filled in the board's language"
    assert board.text(cols["address_line_1"]) == "Paul-Klinger-Straße 1"
