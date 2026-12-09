"""
House-number ranges ("10-12") and suffixes ("12a"). HERE returns one building only
("10" for "10-12"), so when HERE's number is part of what the user typed, the app keeps
the user's house number. Otherwise HERE's answer is used, as before. A house number
never makes an item Stuck. The client's real cases: Reifen Stiebling (Jean-Vogel-Straße
10-12, Herne) and Messink (Berliner Straße 109-111, Wermelskirchen) in the Vendors group.
"""
import pytest

from app.features.address_validator import here, service
from app.features.address_validator.boards import boards

from .conftest import C, TOKEN

VENDORS_BOARD_ID = "5094089644"  # ✅Sandbox Address Master Board, where the Vendors group is
V = boards()[VENDORS_BOARD_ID]["columns"]


def run(payload, mode=None):
    return service.action(payload, mode, TOKEN)


# ---------- the rule ----------

@pytest.mark.parametrize("user_line, here_street, here_number, expected", [
    # ranges: HERE answers one building of the range
    ("Jean-Vogel-Straße 10-12", "Jean-Vogel-Straße", "10", "Jean-Vogel-Straße 10-12"),
    ("Berliner Straße 109-111", "Berliner Straße", "109", "Berliner Straße 109-111"),
    ("Laurenzistraße 15–17", "Laurenzistraße", "15", "Laurenzistraße 15–17"),  # en dash
    ("Hauptstraße 10 - 12", "Hauptstraße", "11", "Hauptstraße 10 - 12"),
    ("Am Weg 3/5", "Am Weg", "5", "Am Weg 3/5"),
    # HERE's street spelling is still used
    ("Jean-Vogel-Str. 10-12", "Jean-Vogel-Straße", "10", "Jean-Vogel-Straße 10-12"),
    # letter suffixes and sub-numbers
    ("Hauptstraße 12a", "Hauptstraße", "12", "Hauptstraße 12a"),
    ("Hauptstraße 12 B", "Hauptstraße", "12", "Hauptstraße 12 B"),
    ("Hauptstraße 10/1", "Hauptstraße", "10", "Hauptstraße 10/1"),
    # HERE found the street but no building
    ("Jean-Vogel-Straße 10-12", "Jean-Vogel-Straße", "", "Jean-Vogel-Straße 10-12"),
])
def test_users_house_number_is_kept(user_line, here_street, here_number, expected):
    assert here.keep_house_number(user_line, here_street, here_number) == expected


@pytest.mark.parametrize("user_line, here_street, here_number", [
    ("Borsigstraße 15", "Borsigstraße", "15"),        # same number
    ("Borsigstr. 15", "Borsigstraße", "15"),          # same number: HERE's spelling, as before
    ("Weg 10–12", "Weg", "10-12"),                    # HERE has the range itself
    # HERE found another building: the user's number is wrong, HERE's is used
    ("Borsigstr. 20", "Borsigstraße", "10"),
    ("Jean-Vogel-Straße 20-22", "Jean-Vogel-Straße", "10"),
    ("Hauptstraße 12a", "Hauptstraße", "14"),
    # not a believable range
    ("Jean-Vogel-Straße 10-500", "Jean-Vogel-Straße", "10"),
    ("Jean-Vogel-Straße 12-10", "Jean-Vogel-Straße", "10"),
    ("Industriegebiet Treysa-Nord", "Treysaer Straße", "1"),  # no house number typed
    ("Jean-Vogel-Straße 10-12", "", ""),              # HERE found no street
])
def test_heres_line_is_used_as_before(user_line, here_street, here_number):
    assert here.keep_house_number(user_line, here_street, here_number) is None


# ---------- through the app ----------

def test_stiebling_on_the_vendors_board_keeps_the_range(board):
    """The reported bug: Address Line 1 edited → Full Address and the pin lost '-12'.
    This board keeps what people typed: HERE fills the empty City and State (German) and
    never Province; Complete Address is built from the row's own columns."""
    board.new_item({V["address_line_1"]: "Jean-Vogel-Straße 10-12", V["postcode"]: "44625",
                    V["country"]: "Deutschland"}, VENDORS_BOARD_ID)
    r = run(board.block_payload(VENDORS_BOARD_ID), "fields")

    assert r["isComplete"] is True
    assert board.text(V["address_line_1"]) == "Jean-Vogel-Straße 10-12"
    assert board.text(V["full_address"]) == \
        "Jean-Vogel-Straße 10-12, 44625, Herne, Nordrhein-Westfalen, Deutschland"
    assert board.text(V["location"]) == "Jean-Vogel-Straße 10-12, 44625 Herne, Deutschland"
    assert board.mutations[0][V["location"]]["street"]["long_name"] == "Jean-Vogel-Straße 10-12"
    assert board.text(V["city"]) == "Herne"


def test_messink_keeps_the_range(board):
    board.new_item({C["address_line_1"]: "Berliner Straße 109-111", C["postcode"]: "42929"})
    r = run(board.block_payload(), "fields")

    assert r["isComplete"] is True
    assert board.text(C["full_address"]).startswith("Berliner Straße 109-111, 42929, Wermelskirchen, ")
    assert board.text(C["status"]) == "Complete"


def test_a_number_here_does_not_confirm_keeps_the_typed_range(board):
    """User typed 20-22, HERE found building 10: the typed number wins (Kapil's rule on every
    board since 09.12.2026); not Stuck."""
    board.new_item({C["address_line_1"]: "Jean-Vogel-Straße 20-22", C["postcode"]: "44625"})
    r = run(board.block_payload(), "fields")

    assert r["isComplete"] is True
    assert board.text(C["address_line_1"]) == "Jean-Vogel-Straße 20-22"  # Address Line 1 is never overwritten here
    assert board.text(C["full_address"]).startswith("Jean-Vogel-Straße 20-22, 44625, Herne, ")
    assert board.text(C["status"]) == "Complete"


def test_full_address_with_a_range_keeps_it_in_address_line_1(board):
    full = "Laurenzistraße 15–17, 96129 Strullendorf, Germany"
    board.new_item({C["full_address"]: full})
    r = run(board.block_payload(), "address")

    assert r["isComplete"] is True
    assert board.text(C["address_line_1"]) == "Laurenzistraße 15–17"
    assert board.text(C["postcode"]) == "96129"
    assert board.text(C["full_address"]) == full  # never overwritten in this mode

    # monday's echo for the app's own write is still ignored
    assert run(board.block_payload(), "fields")["skipped"] is True


def test_ranges_do_not_start_a_write_loop_after_restart(board):
    board.new_item({C["full_address"]: "Laurenzistraße 15–17, 96129 Strullendorf, Germany"})
    run(board.block_payload(), "address")

    service.recent_writes.clear()
    r1 = run(board.block_payload(), "fields")
    assert r1["written"] == []  # the typed Full Address still matches Line 1 / Postcode: kept
    assert board.text(C["full_address"]) == "Laurenzistraße 15–17, 96129 Strullendorf, Germany"

    service.recent_writes.clear()
    assert run(board.block_payload(), "address")["written"] == []
    service.recent_writes.clear()
    assert run(board.block_payload(), "fields")["written"] == []


def test_postcode_mismatch_is_still_stuck_with_a_range(board):
    """The old Stuck rules are unchanged: a wrong postcode is still Stuck."""
    board.new_item({C["address_line_1"]: "Jean-Vogel-Straße 10-12", C["postcode"]: "99999", C["city"]: "Old City"})
    r = run(board.block_payload(), "fields")

    assert r["isComplete"] is False
    assert "Postcode mismatch" in r["reason"]
    assert board.text(C["city"]) == "Old City"
    assert list(board.mutations[0]) == [C["status"]]


def test_the_kept_house_number_is_logged(board, caplog):
    caplog.set_level("INFO", logger="address_validator")
    board.new_item({C["address_line_1"]: "Jean-Vogel-Straße 10-12", C["postcode"]: "44625"})
    run(board.block_payload(), "fields")

    messages = [r.getMessage() for r in caplog.records if r.name == "address_validator"]
    assert 'Item 111 [fields]: kept house number "Jean-Vogel-Straße 10-12" (HERE has "Jean-Vogel-Straße 10")' \
        in messages
