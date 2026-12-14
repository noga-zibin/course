"""Reviewed catalog flags cover every fixture and publish only guarded metadata."""
import hashlib
import json
from pathlib import Path

import pytest

from game_platform.tools import publish_public_state_flags as publisher
from game_platform.agent_import import GameImport
from game_platform.game_logic import GameLogic
from game_platform.public_game_state import uses_public_rules_state

ROOT = Path(__file__).resolve().parents[1]
HIDDEN_FIXTURES = {"battleship", "catan", "crazy_eights", "go_fish", "quartets", "guess_who",
                   "hearts", "memory", "spades", "thirty_one", "pedro",
                   "big_two", "court_piece",
                   "dos", "catch_the_ten", "mille_bornes",
                   "sergeant_major", "mau_mau", "conquian", "snap", "slapjack",
                   "whist", "scopa", "cartographers",
                   "lanterntrails", "crownfields", "walledmeadows", "carioca", "threethirteen", "castlerows", "codenames", "love_letter",
                   "mastermind", "scattergories", "ticket_to_ride_europe",
                   "lantern_quay", "beacon_blackout", "tidepool_atlas"}

# These migrations retain per-viewer projections for hidden hands, codes,
# server random seeds, fog-of-war boards, and the archived panel engine.
HIDDEN_FIXTURES.update({
    "auction_whist", "bid_euchre", "bourre", "oh_hell", "pinochle", "rams",
    "mariage", "one_thousand_one", "skitgubbe", "trappola", "trekort", "tute", "twenty_nine",
    "brandeln", "forty_five", "rook", "swedish_whist",

    "carrot_dash",
    "cuarenta", "escoba",
    "basra", "tablanet",
    "parques",
    "bulls_and_cows_bulgarian", "bulls_and_cows_notebook", "hangman", "lingo", "mastermind_shared_code",
    "labyrinth", "rock_paper_scissors", "tombola",
    "baccarat", "casino_war_duel", "faro", "five_card_draw", "mississippi_stud", "three_card_brag",
    "brag", "guts", "red_dog", "sette_e_mezzo_single_deal", "trente_et_quarante",
    "blackjack_dealer_duel", "oicho_kabu", "sette_e_mezzo",
    "authors", "beggar_my_neighbour", "black_peter", "go_fish_duel", "happy_families",
    "old_maid_blind_draw", "war_flip_duel",
    "coloretto", "for_sale", "high_society", "medici", "modern_art_open_auction", "no_thanks",
    "black_box", "enchanted_forest", "ghost", "kims_game",
    "clue_jr", "mall_madness", "mystery_date",
    "diamant", "set_game", "six_card_golf_duel",
    "comet", "keltis", "pit", "qin",
    "acquire", "biblios", "modern_art_painting_auction", "ra",
    "codenames_four_players", "mafia", "spyfall", "the_resistance",
    "crazy_eights_two_player", "daifugo", "makao", "paskahousu",
    "president_duel", "president_rounds", "tien_len", "vandtia",
    "egyptian_rat_screw", "spoons", "war_open_battle",
    "bierkopf", "bisca", "briscan", "gaigel", "koenigrufen", "put", "triomphe", "watten",
    "binokel", "bura", "julepe", "mouche", "ninety_nine_trick", "ruff_and_honours", "tarocchi", "vira",
    "cucu", "fox_in_the_forest", "kille_varmland", "michigan", "poch",
    "yaniv", "tonk", "chinchon", "phom",
    "balloon_cup", "dead_mans_draw", "hanamikoji", "sea_salt_and_paper",
    "pai_gow", "tapp_tarock",
    "blackjack_table", "brazilian_truco",

    "laser_reflection", "orapa_mine",
    "cinch", "lost_cities", "lost_cities_single_round",
    "casino", "go_stop", "koi_koi",
    "baker_street", "cluedo", "fury_of_dracula", "micromacro", "mystery_of_the_abbey",
    "heroquest", "laurel_chariots", "niagara", "smugglers_tide",
    "buraco", "indian_rummy", "tong_its",
    "brass_lancashire", "frontier_rails", "pandemic_legacy",
    "princes_of_florence", "through_the_ages",
    "back_to_the_future_back_in_time", "burgle_bros", "commands_and_colors_ancients", "domaine",
    "fresco", "lewis_and_clark", "wallenstein",
    "a_few_acres_of_snow", "dragon_castle", "oath",
    "elfer_raus", "speed", "spit",
    "cabo", "golf_face_up_columns", "schwimmen",
    "goita", "nain_jaune", "spellbinder", "the_little_orchard",
    "cheat_bs", "cheat_duel", "monopoly_deal", "sleeping_queens", "unstable_unicorns",
    "anagrams",
    "biriba", "continental_rummy", "remigio", "samba",
    "bastra", "last_card", "macau", "one_card", "tablanette", "whot", "zwickern",

    "1000_blank_white_cards", "agram",
    "aluette", "bagels", "barbut",
    "bau_cua",
    "bavarian_tarock", "beetle", "bester_bube", "bete", "black_maria",
    "boston",
    "brisca", "brusquembille", "buckaroo",
    "bulls_and_cows_duel", "bulls_and_cows_letters", "calabresella", "chicago",
    "cho_han", "chuck_a_luck",
    "coinche", "cosmic_wimpout",
    "crocodile_dentist", "crown_and_anchor", "cucumber",
    "dialect",
    "doppelkopf", "dordle",
    "dreidel", "dreierles", "dreiertarock",

    "five_hundred",
    "for_the_queen", "funfzehnern",
    "general_knowledge_trivia", "geography_trivia", "german_whist",
    "gift_trap", "grand_bulls_and_cows", "hazard",
    "here_comes_an_old_soldier_from_botany_bay",
    "history_trivia", "how_to_host_a_murder", "hunt_the_thimble",
    "i_packed_my_bag", "incan_gold", "jass", "jenga", "jotto",
    "jungle_speed", "karnoffel", "keno", "kerplunk", "kitsune_bakuchi",
    "klaberjass", "knockout_whist", "knuffeln", "kriegspiel",
    "loaded_questions", "macao",
    "mastermind_duel", "masterpiece",
    "mexico", "microscope", "mini_bulls_and_cows", "mini_mastermind",
    "movie_trivia", "once_upon_a_time",
    "pass_the_parcel", "pass_the_pigs", "perfection",
    "pin_the_tail_on_the_donkey", "poker_dice", "polignac",
    "pop_up_pirate", "preference", "psychiatrist", "quadrille",
    "ramsch", "relative_insanity", "reversis",
    "ristikontra", "san_marco", "schafkopf", "science_trivia",
    "scissors", "scruples", "sedma", "seven_wonders_cities", "sic_bo",
    "squeak_piggy_squeak", "sueca",
    "super_mastermind", "tarneeb",
    "the_extraordinary_adventures_of_baron_munchausen",
    "the_magic_labyrinth",
    "ultimate_mastermind", "utter_nonsense",
    "vint", "white_elephant_gift_exchange",
    "wink_murder", "word_chain", "wordle", "would_you_rather",
    "zwikken",
    # The market reserve and tile racks carry private state.
    "junction_words", "scrabble", "spectrum_ladder",
    # Original mobile replacements serve a player-specific view.
    "alibi_archive", "barnyard_relay", "crossroads_journal",
    "era_weavers", "four_seasons_commons", "impossible_postcards",
    "lantern_labyrinth", "relay_nine", "signal_lexicon", "straight_face_studio",
    "thread_and_tale", "trouble_ledger",
    # These games expose a player's hand or reserve only in that player's view.
    "trivial_pursuit",
    "auction_bridge", "bauernskat", "cego", "clabber", "dominion_cornucopia",
    "ganjifa", "madiao", "minchiate", "tarokk", "tien_gow",
})


def test_every_declarative_fixture_explicitly_classifies_its_gameplay_state():
    packages = {path.stem: json.loads(path.read_text())
                for path in (ROOT / "games/declarative").glob("*.json")
                if path.stem not in {"backgammon.schema", "aluette_text"}}
    assert {"backgammon", "chess", "nim", "tictactoe"} <= packages.keys()
    assert HIDDEN_FIXTURES <= packages.keys()
    reviewed_handoffs = json.loads((ROOT / "games/pass-and-play-handoffs.json").read_text())
    shared_boards = set(reviewed_handoffs["checked_in_shared_board"])
    assert shared_boards <= HIDDEN_FIXTURES
    for kind, package in packages.items():
        if kind in shared_boards:
            assert package["pass_and_play_handoff"] is False, kind
        if package["all_state_public"]:
            assert "pass_and_play_handoff" not in package, kind
        assert package["all_state_public"] is (kind not in HIDDEN_FIXTURES), kind
        assert uses_public_rules_state(package["all_state_public"], package["server_code"]) is (kind not in HIDDEN_FIXTURES), kind
        if package["all_state_public"]:
            contract = package["unit_tests"]
            assert contract["view_schema"] == contract["state_schema"], kind
            for case in contract["cases"]:
                assert case["view_of_mover"] == case["view_of_other"] == case["state"], (kind, case["name"])
                if "expected_state" in case:
                    assert case["expected_view_of_mover"] == case["expected_view_of_other"] == case["expected_state"], (kind, case["name"])

    bundled = json.loads((ROOT / "frontends/portal/src/core/bundled-tictactoe.json").read_text())
    native = json.loads((ROOT / "tests/fixtures/declarative/connect4-native-package.json").read_text())
    assert bundled["all_state_public"] is True
    assert native["game"]["all_state_public"] is True


@pytest.mark.game_specific
@pytest.mark.parametrize("kind", ["abalone", "chinese_checkers", "havannah"])
def test_public_hex_games_expose_the_complete_rules_state_to_every_viewer(kind):
    package = json.loads((ROOT / "games/declarative" / f"{kind}.json").read_text())
    assert package["all_state_public"] is True
    body = GameImport.model_validate(package)
    logic = GameLogic(body.server_code, game_schemas=body.game_schemas())
    for case in body.unit_tests["cases"]:
        state, ctx = case["state"], case["ctx"]
        for viewer in [None, *[player["id"] for player in ctx["players"]]]:
            view = logic.call("viewFor", state, viewer, ctx=ctx, seed=case["ctx"]["seed"])
            assert view == state, (kind, case["name"], viewer)


def row_and_current(public=True):
    digest = hashlib.sha256(b"reviewed rules").hexdigest()
    row = {"id": "existing", "version": 7, "name": "Existing game",
           "server_code_sha256": digest, "all_state_public": public,
           "reason": "Shared board."}
    game = {"id": "existing", "version": 7, "renderer_type": "declarative",
            "server_code": "reviewed rules", "all_state_public": False}
    return row, game


def test_manifest_covers_the_reviewed_catalog_and_both_visibility_classes():
    rows = publisher.reviewed_games(publisher.MANIFEST)
    assert len(rows) == 229
    assert {row["all_state_public"] for row in rows} == {False, True}
    by_name = {row["name"]: row for row in rows}
    for name in ("Backgammon", "Chess (Declarative)", "Yacht", "Yut Nori"):
        assert by_name[name]["all_state_public"] is True
    for name in ("Poker", "Memory pairs", "Perudo", "Codenames", "Zendo"):
        assert by_name[name]["all_state_public"] is False


def test_publisher_only_patches_the_boolean_and_secret_then_accepts_reruns(monkeypatch):
    row, game = row_and_current()
    writes = []

    def request(base, path, body=None):
        assert path == "/games/existing"
        if body is not None:
            writes.append(body)
            game.update(all_state_public=body["all_state_public"], version=8)
        return dict(game)

    monkeypatch.setattr(publisher, "request", request)
    result = publisher.publish("https://example.test", [row], secret="private")
    assert writes == [{"all_state_public": True,
                       "game_addition_request_id_and_secret": "private"}]
    assert result[0]["action"] == "updated"
    assert publisher.publish("https://example.test", [row], secret="private")[0]["action"] == "already_current"
    assert len(writes) == 1


@pytest.mark.parametrize("changed", [{"version": 8}, {"server_code": "edited rules"},
                                     {"renderer_type": "html"}])
def test_whole_plan_is_guarded_before_any_writes(monkeypatch, changed):
    row, current = row_and_current()
    other = {**row, "id": "changed"}
    writes = []

    def request(base, path, body=None):
        if body is not None:
            writes.append(body)
        return {**current, **({"id": "changed", **changed} if path.endswith("changed") else {})}

    monkeypatch.setattr(publisher, "request", request)
    with pytest.raises(ValueError, match="changed since review"):
        publisher.publish("https://example.test", [row, other], secret="private")
    assert writes == []


def test_publisher_refuses_applying_against_an_undeployed_api(monkeypatch):
    row, current = row_and_current()
    current.pop("all_state_public")
    monkeypatch.setattr(publisher, "request", lambda *args: current)
    with pytest.raises(ValueError, match="Deploy"):
        publisher.publish("https://example.test", [row], secret="private")
