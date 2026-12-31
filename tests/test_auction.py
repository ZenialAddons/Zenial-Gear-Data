import hashlib
import json
import unittest

from pipeline import auction, items as I


def sparse(name, **kw):
    row = {"Display_lang": name, "Bonding": "0", "OverallQualityID": "1", "InventoryType": "0",
           "RequiredLevel": "0", "SellPrice": "13"}
    row.update(kw)
    return row


def tables():
    t = object.__new__(I.Tables)
    t.sparse = {
        2589: sparse("Linen Cloth"),
        2592: sparse("Wool Cloth", OverallQualityID="1", SellPrice="41"),
        6948: sparse("Hearthstone", Bonding="1"),
        5000: sparse("Quest Thing", Bonding="4"),
        5001: sparse("Equip Thing", Bonding="2", OverallQualityID="3", InventoryType="5", RequiredLevel="40"),
        5002: sparse("Test Sword"),
        5003: sparse(""),
        5004: sparse("No Item Row"),
        21342: sparse("Core Felcloth Bag", Bonding="2", ContainerSlots="28"),
        929: sparse("Healing Potion"),
    }
    t.sparse_de = {2589: {"Display_lang": "Leinenstoff"}, 2592: {"Display_lang": "Wool Cloth"}}
    t.item = {
        2589: {"ClassID": "7", "SubclassID": "5", "IconFileDataID": "132889"},
        2592: {"ClassID": "7", "SubclassID": "5", "IconFileDataID": "0"},
        5001: {"ClassID": "4", "SubclassID": "2", "IconFileDataID": "0"},
        21342: {"ClassID": "1", "SubclassID": "1", "IconFileDataID": "0"},
        929: {"ClassID": "0", "SubclassID": "1", "IconFileDataID": "0"},
    }
    potion = {"TriggerType": "0", "SpellID": "441"}
    t.item_effects = {929: [potion, potion, {"TriggerType": "6", "SpellID": "441"}], 5001: [potion]}
    t.spell_en = {441: "Restores $s1 health."}
    t.spell_de = {441: "Stellt $s1 Gesundheit wieder her."}
    t.spell_effects = {441: [{"EffectBasePointsF": "400", "Variance": "0.25"}]}
    t.look_icon = {5001: 777}
    return t


class AuctionItemsTest(unittest.TestCase):
    def setUp(self):
        self.rows = auction.auction_items(tables())

    def test_row_follows_the_contract(self):
        self.assertEqual(self.rows[2589], ["Linen Cloth", "Leinenstoff", 132889, 1, 7, 5, 0, 0, 13, 0, 0, None])

    def test_german_equal_or_missing_is_null(self):
        self.assertIsNone(self.rows[2592][1])
        self.assertIsNone(self.rows[5001][1])

    def test_missing_german_comes_from_the_finished_items(self):
        german = auction.german_names({"5001": {"n": "Equip Thing", "de": "Ding"}, 5004: {"n": "Old Name", "de": "Alt"},
                                       2589: {"n": "Linen Cloth", "de": "Anders"}, 2592: {"n": "Wool Cloth"}})
        rows = auction.auction_items(tables(), german)
        self.assertEqual(rows[5001][1], "Ding")
        self.assertIsNone(rows[5004][1])  # renamed since: the old German name no longer fits
        self.assertEqual(rows[2589][1], "Leinenstoff")

    def test_icon_falls_back_to_appearance_then_zero(self):
        self.assertEqual(self.rows[5001][2], 777)
        self.assertEqual(self.rows[2592][2], 0)

    def test_slot_level_and_sell(self):
        self.assertEqual(self.rows[5001][4:9], [4, 2, 5, 40, 13])
        self.assertEqual(self.rows[2592][8], 41)

    def test_bag_slots_and_binding(self):
        self.assertEqual(self.rows[21342][9:], [28, 2, None])

    def test_effects_once_with_the_range_of_the_value(self):
        self.assertEqual(self.rows[929][11], [["use", "Restores 350 to 450 health.", "Stellt 350 bis 450 Gesundheit wieder her."]])
        self.assertEqual(I.render_spell_text(tables(), 441, "enUS"), "Restores 400 health.")

    def test_long_times_like_in_the_game(self):
        t = tables()
        t.spell_en, t.spell_de = {1: "Lasts $d."}, {1: "Dauer: $d."}
        for ms, en, de in ((10000, "10 sec", "10 Sek."), (90000, "90 sec", "90 Sek."), (120000, "2 min", "2 Min."),
                           (3600000, "1 hour", "1 Std."), (7200000, "2 hours", "2 Std.")):
            t.spell_duration = {1: ms}
            self.assertEqual(I._fx_text(t, 1, as_game=True), ("Lasts %s." % en, "Dauer: %s." % de))
        self.assertEqual(I.render_spell_text(t, 1, "enUS"), "Lasts 7200 sec.")

    def test_armor_leaves_its_effects_to_the_gear_data(self):
        self.assertIsNone(self.rows[5001][11])

    def test_bind_on_pickup_quest_test_and_nameless_are_left_out(self):
        for iid in (6948, 5000, 5002, 5003):
            self.assertNotIn(iid, self.rows)

    def test_item_without_item_row_is_kept(self):
        self.assertEqual(self.rows[5004][4:6], [0, 0])


class AuctionRenderTest(unittest.TestCase):
    def test_sorted_one_record_per_line_valid_json(self):
        text = auction.render("1.60.1.1", auction.auction_items(tables()))
        self.assertTrue(text.endswith("}}\n"))
        self.assertNotIn("\r", text)
        data = json.loads(text)
        self.assertEqual(data["schema"], 1)
        self.assertEqual(data["game"], "1.60.1.1")
        self.assertEqual(data["columns"], auction.COLUMNS)
        ids = [int(k) for k in data["items"]]
        self.assertEqual(ids, sorted(ids))
        lines = [l for l in text.split("\n") if l.startswith('"2589"')]
        self.assertEqual(len(lines), 1)

    def test_same_input_same_bytes(self):
        a = auction.render("g", auction.auction_items(tables()))
        b = auction.render("g", auction.auction_items(tables()))
        self.assertEqual(a, b)

    def test_manifest_hashes_the_file(self):
        data = auction.render("g", auction.auction_items(tables())).encode("utf-8")
        m = auction.manifest("g", data)
        sha = hashlib.sha256(data).hexdigest()
        self.assertEqual(m, {"schema": 1, "revision": sha[:16], "sha256": sha, "bytes": len(data), "game": "g"})


if __name__ == "__main__":
    unittest.main()
