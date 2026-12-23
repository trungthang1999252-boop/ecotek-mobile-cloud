"""Unit tests for ConfigStore and grid pagination logic."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from src.config_store import (
    DEFAULT_GRID_ZOOM,
    MAX_ZOOM,
    MIN_ZOOM,
    ConfigStore,
    clamp_zoom,
    normalize_layout_mode,
)


class TestConfigStore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_cfg_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_defaults_created_on_first_load(self) -> None:
        store = ConfigStore(self.tmp_dir)
        self.assertEqual(len(store.accounts), 4)
        self.assertEqual(store.layout_mode, "1x1")
        self.assertEqual(store.grid_zoom, DEFAULT_GRID_ZOOM)
        self.assertEqual(store.active_account_id, store.accounts[0].id)
        self.assertTrue((self.tmp_dir / "config.json").exists())
        for acc in store.accounts:
            self.assertTrue(acc.profile_name.startswith("acc_"))
            self.assertTrue(acc.profile_name.isascii())

    def test_crud_and_utf8_persistence(self) -> None:
        store = ConfigStore(self.tmp_dir)
        added = store.add_account("Nguyễn Văn Đức", "012345678901 - B2")
        self.assertEqual(len(store.accounts), 5)
        self.assertTrue(added.profile_name.isascii())

        store.update_account(added.id, "Trần Thị Minh", "098765432100 - B1")
        store.set_layout_mode("2x2")
        store.set_grid_zoom(0.75)
        store.set_active_account(added.id, save=True)

        reloaded = ConfigStore(self.tmp_dir)
        self.assertEqual(len(reloaded.accounts), 5)
        self.assertEqual(reloaded.layout_mode, "2x2")
        self.assertEqual(reloaded.grid_zoom, 0.75)
        self.assertEqual(reloaded.active_account_id, added.id)
        acc = reloaded.get_account(added.id)
        self.assertIsNotNone(acc)
        self.assertEqual(acc.name, "Trần Thị Minh")
        self.assertEqual(acc.note, "098765432100 - B1")

    def test_batch_add_filters_empty_and_parses_notes(self) -> None:
        store = ConfigStore(self.tmp_dir)
        created = store.add_accounts_batch(
            [
                "",
                "   ",
                "Lê Văn An | 001122334455",
                "Phạm Thị Bình",
                " | only note ignored",
                "Hoàng C | Hạng C | thêm",
            ]
        )
        self.assertEqual(len(created), 3)
        self.assertEqual(created[0].name, "Lê Văn An")
        self.assertEqual(created[0].note, "001122334455")
        self.assertEqual(created[1].name, "Phạm Thị Bình")
        self.assertEqual(created[1].note, "")
        self.assertEqual(created[2].name, "Hoàng C")
        self.assertEqual(created[2].note, "Hạng C | thêm")

    def test_move_account(self) -> None:
        store = ConfigStore(self.tmp_dir)
        first_id = store.accounts[0].id
        second_id = store.accounts[1].id
        self.assertFalse(store.move_account(first_id, -1))
        self.assertTrue(store.move_account(first_id, 1))
        self.assertEqual(store.accounts[0].id, second_id)
        self.assertEqual(store.accounts[1].id, first_id)

    def test_delete_active_and_last_account_safe(self) -> None:
        store = ConfigStore(self.tmp_dir)
        ids = [acc.id for acc in store.accounts]
        store.set_active_account(ids[0], save=True)
        self.assertTrue(store.delete_account(ids[0]))
        self.assertEqual(store.active_account_id, ids[1])

        # Delete all remaining accounts — store keeps 1 fallback account.
        for acc_id in ids[1:]:
            self.assertTrue(store.delete_account(acc_id))
        self.assertEqual(len(store.accounts), 1)
        self.assertEqual(store.active_account_id, store.accounts[0].id)
        self.assertTrue(store.accounts[0].profile_name.isascii())

    def test_grid_pagination_and_page_lookup(self) -> None:
        store = ConfigStore(self.tmp_dir)
        store.add_accounts_batch(["HV 5", "HV 6", "HV 7"])  # total = 7

        items, page, total = store.get_visible_slice("1x1", 0)
        self.assertEqual((len(items), page, total), (1, 0, 7))

        items, page, total = store.get_visible_slice("2x1", 99)
        self.assertEqual((len(items), page, total), (1, 3, 4))

        items, page, total = store.get_visible_slice("2x2", 0)
        self.assertEqual((len(items), page, total), (4, 0, 2))
        items2, page2, total2 = store.get_visible_slice("2x2", 1)
        self.assertEqual((len(items2), page2, total2), (3, 1, 2))

        items3, page3, total3 = store.get_visible_slice("3x2", 1)
        self.assertEqual((len(items3), page3, total3), (1, 1, 2))

        self.assertEqual(store.page_for_account(store.accounts[0].id, "2x2"), 0)
        self.assertEqual(store.page_for_account(store.accounts[4].id, "2x2"), 1)
        self.assertEqual(store.page_for_account(store.accounts[6].id, "3x2"), 1)

    def test_clamp_zoom(self) -> None:
        self.assertEqual(clamp_zoom(0.1), MIN_ZOOM)
        self.assertEqual(clamp_zoom(5.0), MAX_ZOOM)
        self.assertEqual(clamp_zoom("bad"), 1.0)
        self.assertEqual(clamp_zoom(float("nan")), 1.0)
        self.assertEqual(clamp_zoom(0.854), 0.85)

    def test_mobile_settings_and_token_persistence(self) -> None:
        store = ConfigStore(self.tmp_dir)
        self.assertTrue(store.mobile_enabled)
        self.assertEqual(store.mobile_port, 8765)
        token1 = store.mobile_token
        self.assertGreaterEqual(len(token1), 12)

        # Reload preserves the exact same token (so phone home-screen icon keeps working).
        reloaded = ConfigStore(self.tmp_dir)
        self.assertEqual(reloaded.mobile_token, token1)

        token2 = reloaded.regenerate_mobile_token()
        self.assertNotEqual(token2, token1)
        reloaded2 = ConfigStore(self.tmp_dir)
        self.assertEqual(reloaded2.mobile_token, token2)

    def test_4x2_3x3_layouts_and_reminder_minutes(self) -> None:
        store = ConfigStore(self.tmp_dir)
        store.add_accounts_batch([f"HV {i}" for i in range(5, 11)])  # total = 10
        items_4x2, page_4x2, total_4x2 = store.get_visible_slice("4x2", 0)
        self.assertEqual((len(items_4x2), page_4x2, total_4x2), (8, 0, 2))
        items_3x3, page_3x3, total_3x3 = store.get_visible_slice("3x3", 1)
        self.assertEqual((len(items_3x3), page_3x3, total_3x3), (1, 1, 2))

        self.assertEqual(store.reminder_minutes, 5)
        self.assertTrue(store.timer_panel_open)
        store.set_reminder_minutes(10)
        store.timer_panel_open = False
        store.save()
        reloaded = ConfigStore(self.tmp_dir)
        self.assertEqual(reloaded.reminder_minutes, 10)
        self.assertFalse(reloaded.timer_panel_open)
        store.set_reminder_minutes(0)
        self.assertEqual(ConfigStore(self.tmp_dir).reminder_minutes, 0)
        store.set_reminder_minutes(999)
        self.assertEqual(store.reminder_minutes, 5)

    def test_focus_layout_and_web_button_boost(self) -> None:
        store = ConfigStore(self.tmp_dir)
        self.assertTrue(store.web_button_boost)
        self.assertTrue(store.pin_scroll_enabled)
        self.assertEqual(normalize_layout_mode("FOCUS"), "focus")

        store.set_layout_mode("focus")
        store.set_web_button_boost(False)
        store.set_pin_scroll_enabled(False)
        reloaded = ConfigStore(self.tmp_dir)
        self.assertEqual(reloaded.layout_mode, "focus")
        self.assertFalse(reloaded.web_button_boost)
        self.assertFalse(reloaded.pin_scroll_enabled)

        # Single account in focus mode
        single_dir = Path(tempfile.mkdtemp(prefix="ecotek_focus_single_"))
        try:
            s1 = ConfigStore(single_dir)
            for aid in [a.id for a in s1.accounts[1:]]:
                s1.delete_account(aid)
            main_acc, side, page, total = s1.get_focus_slice(s1.accounts[0].id, 0)
            self.assertEqual(main_acc.id, s1.accounts[0].id)
            self.assertEqual((side, page, total), ([], 0, 1))
        finally:
            shutil.rmtree(single_dir, ignore_errors=True)

        # 7 accounts: 1 main + 6 side on 1 page
        store.add_accounts_batch(["HV 5", "HV 6", "HV 7"])
        target_main = store.accounts[2]
        main_acc, side, page, total = store.get_focus_slice(target_main.id, 0)
        self.assertEqual(main_acc.id, target_main.id)
        self.assertEqual((len(side), page, total), (6, 0, 1))
        self.assertNotIn(target_main.id, [a.id for a in side])

        # 10 accounts: 1 main + 9 others across 2 side pages (6 + 3)
        store.add_accounts_batch(["HV 8", "HV 9", "HV 10"])
        main0, side0, page0, total0 = store.get_focus_slice(store.accounts[0].id, 0)
        main1, side1, page1, total1 = store.get_focus_slice(store.accounts[0].id, 99)
        self.assertEqual(main0.id, store.accounts[0].id)
        self.assertEqual((len(side0), page0, total0), (6, 0, 2))
        self.assertEqual(main1.id, store.accounts[0].id)
        self.assertEqual((len(side1), page1, total1), (3, 1, 2))
        self.assertEqual(store.page_for_account(store.accounts[6].id, "focus"), 0)

    def test_sync_batch_cccd_accounts_zero_duplicates(self) -> None:
        store = ConfigStore(self.tmp_dir)
        # Seed 1 existing CCCD account and 1 custom non-CCCD account alongside 2 empty placeholders
        store.update_account(store.accounts[0].id, "Học viên 1", "038095001234")
        store.update_account(store.accounts[1].id, "Ghi chú riêng", "Lớp chiều")
        existing_cccd_id = store.accounts[0].id
        custom_note_id = store.accounts[1].id

        entries = [
            ("Nguyễn Văn An", "038095001234"),
            ("Nguyễn Văn An trùng", "038095001234"),  # duplicate must be ignored
            ("Trần Thị Bình", "001198004567"),
            ("Lê Văn Cường", "079201008912"),
            ("Invalid short", "0912345678"),         # non-12-digit ignored
        ]
        batch_accounts, removed_ids = store.sync_batch_cccd_accounts(
            entries,
            remove_empty_placeholders=True,
            move_to_front=True,
        )

        # Strictly 3 unique CCCDs -> 3 unique accounts (1-to-1)
        self.assertEqual(len(batch_accounts), 3)
        self.assertEqual(
            [a.cccd for a in batch_accounts],
            ["038095001234", "001198004567", "079201008912"],
        )
        # Existing CCCD account reused and renamed from generic "Học viên 1"
        self.assertEqual(batch_accounts[0].id, existing_cccd_id)
        self.assertEqual(batch_accounts[0].name, "Nguyễn Văn An")
        # Custom non-CCCD account was preserved (never deleted)
        self.assertIsNotNone(store.get_account(custom_note_id))
        self.assertEqual(removed_ids, [])
        self.assertEqual(len(store.accounts), 4)
        self.assertEqual(len({a.id for a in store.accounts}), 4)
        self.assertEqual(len({a.cccd for a in store.accounts if a.cccd}), 3)

        # Verify persistence across reload
        reloaded = ConfigStore(self.tmp_dir)
        self.assertEqual(reloaded.accounts[0].effective_cccd, "038095001234")
        self.assertEqual(reloaded.accounts[1].cccd, "001198004567")
        self.assertEqual(reloaded.accounts[2].cccd, "079201008912")

    def test_auto_sort_persistence_and_accounts_override_slicing(self) -> None:
        store = ConfigStore(self.tmp_dir)
        self.assertTrue(store.auto_sort_by_timer)
        self.assertFalse(store.set_auto_sort_by_timer(False))
        reloaded = ConfigStore(self.tmp_dir)
        self.assertFalse(reloaded.auto_sort_by_timer)
        self.assertTrue(reloaded.set_auto_sort_by_timer(True))
        self.assertTrue(ConfigStore(self.tmp_dir).auto_sort_by_timer)

        store.add_accounts_batch(["HV 5", "HV 6"])  # total = 6
        reversed_accs = list(reversed(store.accounts))

        vis, page, total = store.get_visible_slice(
            "2x2", 0, accounts_override=reversed_accs
        )
        self.assertEqual((len(vis), page, total), (4, 0, 2))
        self.assertEqual([a.id for a in vis], [a.id for a in reversed_accs[:4]])

        # Last account in original store is first in reversed_accs -> page 0
        self.assertEqual(
            store.page_for_account(
                store.accounts[-1].id, "2x2", accounts_override=reversed_accs
            ),
            0,
        )
        self.assertEqual(
            store.page_for_account(
                store.accounts[0].id, "2x2", accounts_override=reversed_accs
            ),
            1,
        )

        main_acc, side, f_page, f_total = store.get_focus_slice(
            reversed_accs[0].id, 0, accounts_override=reversed_accs
        )
        self.assertEqual(main_acc.id, reversed_accs[0].id)
        self.assertEqual([a.id for a in side], [a.id for a in reversed_accs[1:]])
        self.assertEqual((f_page, f_total), (0, 1))


if __name__ == "__main__":
    unittest.main()
