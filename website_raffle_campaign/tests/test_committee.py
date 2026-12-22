# Copyright 2026 Canarias Conectada
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from lxml import etree
from psycopg2 import IntegrityError

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import RaffleCommon

KINGS = ("melchor", "gaspar", "baltasar")


@tagged("post_install", "-at_install")
class TestRaffleCommittee(RaffleCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.campaign.winner_mode = "committee"

    def _entries(self, n, campaign=None, valid=True):
        campaign = campaign or self.campaign
        entries = self.env["raffle.entry"]
        for i in range(n):
            entries |= campaign._submit_entry(
                self._data(email=f"c{campaign.id}x{i}@example.com"),
                self._upload(),
                f"10.3.{campaign.id % 250}.{i}",
            )
        if valid:
            entries.action_validate()
        return entries

    def _closed_with_kings(self, n_entries=5, kings=KINGS):
        entries = self._entries(n_entries)
        self.campaign.action_close()
        for entry, king in zip(entries, kings, strict=False):
            entry.action_set_king(king)
        return entries

    # --- winner_mode --------------------------------------------------
    def test_winner_mode_defaults_to_random(self):
        other = self.env["raffle.campaign"].create(
            {
                "name": "Plain raffle",
                "website_id": self.website.id,
                "slug": "plain-raffle",
                "date_start": "2026-12-01",
                "date_end": "2026-12-31",
            }
        )
        self.assertEqual(other.winner_mode, "random")
        self.assertEqual(self.campaign.winner_mode, "committee")

    def test_draw_is_blocked_in_committee_mode(self):
        self._entries(3)
        self.campaign.action_close()
        with self.assertRaises(UserError):
            self.campaign.action_draw()
        self.assertEqual(self.campaign.state, "closed")

    def test_random_mode_draw_still_works(self):
        self.campaign.winner_mode = "random"
        entries = self._entries(3)
        self.campaign.action_close()
        self.campaign.action_draw()
        self.assertEqual(self.campaign.state, "drawn")
        self.assertIn(self.campaign.winner_entry_id, entries)

    # --- selecting kings ---------------------------------------------
    def test_set_king_stores_who_and_when(self):
        entry = self._entries(1)
        self.campaign.action_close()
        entry.action_set_king("melchor")
        self.assertEqual(entry.king, "melchor")
        self.assertEqual(entry.selected_by, self.env.user)
        self.assertTrue(entry.selected_at)

    def test_set_king_reads_the_button_context(self):
        entry = self._entries(1)
        self.campaign.action_close()
        entry.with_context(king="baltasar").action_set_king()
        self.assertEqual(entry.king, "baltasar")

    def test_set_king_rejects_an_unknown_king(self):
        entry = self._entries(1)
        self.campaign.action_close()
        with self.assertRaises(UserError):
            entry.action_set_king("herod")
        self.assertFalse(entry.king)

    def test_one_entry_per_king_per_campaign(self):
        first, second = self._entries(2)
        self.campaign.action_close()
        first.action_set_king("gaspar")
        with self.assertRaises(UserError):
            second.action_set_king("gaspar")
        self.assertFalse(second.king)
        second.action_set_king("baltasar")
        self.assertEqual(second.king, "baltasar")

    def test_unique_index_holds_in_the_database(self):
        first, second = self._entries(2)
        self.campaign.action_close()
        first.action_set_king("gaspar")
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"):
            with self.env.cr.savepoint():
                second.write({"king": "gaspar"})
                second.flush_recordset()

    def test_same_king_in_another_campaign_is_fine(self):
        other = self.campaign.copy(
            {
                "name": "Other",
                "slug": "other-committee",
                "short_path": False,
                "alias_paths": False,
            }
        )
        other.write({"winner_mode": "committee", "state": "open"})
        mine = self._entries(1)
        theirs = self._entries(1, campaign=other)
        self.campaign.action_close()
        other.action_close()
        mine.action_set_king("melchor")
        theirs.action_set_king("melchor")
        self.assertEqual((mine.king, theirs.king), ("melchor", "melchor"))

    def test_only_valid_entries_can_be_crowned(self):
        pending = self._entries(1, valid=False)
        self.campaign.action_close()
        with self.assertRaises(ValidationError):
            pending.action_set_king("melchor")
        pending.action_validate()
        pending.action_set_king("melchor")
        self.assertEqual(pending.king, "melchor")

    def test_anonymized_entry_cannot_be_crowned(self):
        entry = self._entries(1)
        self.campaign.action_close()
        entry._anonymize()
        with self.assertRaises(ValidationError):
            entry.action_set_king("melchor")

    def test_king_needs_a_committee_campaign(self):
        self.campaign.winner_mode = "random"
        entry = self._entries(1)
        self.campaign.action_close()
        with self.assertRaises(ValidationError):
            entry.action_set_king("melchor")

    def test_kings_only_while_the_campaign_is_closed(self):
        entry = self._entries(1)
        with self.assertRaises(UserError):  # still open
            entry.action_set_king("melchor")
        self.campaign.action_close()
        entry.action_set_king("melchor")
        self.campaign.action_confirm_committee()
        with self.assertRaises(UserError):  # drawn
            entry.action_clear_king()
        self.assertEqual(entry.king, "melchor")

    def test_clear_king_blanks_the_audit(self):
        entry, other = self._entries(2)
        self.campaign.action_close()
        entry.action_set_king("melchor")
        entry.action_clear_king()
        self.assertEqual(
            (entry.king, entry.selected_by.id, entry.selected_at),
            (False, False, False),
        )
        other.action_set_king("melchor")  # the slot is free again
        self.assertEqual(other.king, "melchor")

    # --- confirming ---------------------------------------------------
    def test_confirm_with_zero_kings_raises(self):
        self._entries(2)
        self.campaign.action_close()
        with self.assertRaises(UserError):
            self.campaign.action_confirm_committee()
        self.assertEqual(self.campaign.state, "closed")

    def test_confirm_accepts_one_to_three_kings(self):
        for count in (1, 2, 3):
            with self.subTest(kings=count):
                campaign = self.campaign.copy(
                    {
                        "name": f"C{count}",
                        "slug": f"c-{count}",
                        "short_path": False,
                        "alias_paths": False,
                    }
                )
                campaign.write({"winner_mode": "committee", "state": "open"})
                entries = self._entries(3, campaign=campaign)
                campaign.action_close()
                for entry, king in zip(entries, KINGS[:count], strict=False):
                    entry.action_set_king(king)
                campaign.action_confirm_committee()
                self.assertEqual(campaign.state, "drawn")
                self.assertEqual(campaign.drawn_by, self.env.user)
                self.assertTrue(campaign.drawn_at)
                self.assertFalse(campaign.winner_entry_id)
                self.assertEqual(len(entries.filtered("king")), count)

    def test_confirm_chatter_lists_references_only(self):
        entries = self._closed_with_kings(3)
        self.campaign.action_confirm_committee()
        body = self.campaign.message_ids[0].body
        for entry, king in zip(entries, KINGS, strict=False):
            self.assertIn(entry.reference, body)
            self.assertIn(king.capitalize(), body)
        for entry in entries:
            self.assertNotIn(entry.email, body)
            self.assertNotIn(entry.participant_name, body)

    def test_confirm_only_in_committee_mode_and_when_closed(self):
        entries = self._entries(1)
        with self.assertRaises(UserError):  # open
            self.campaign.action_confirm_committee()
        self.campaign.action_close()
        entries.action_set_king("melchor")
        self.campaign.winner_mode = "random"
        with self.assertRaises(UserError):
            self.campaign.action_confirm_committee()
        self.assertEqual(self.campaign.state, "closed")

    def test_void_kings_are_logged_and_dropped(self):
        entries = self._closed_with_kings(3)
        entries[0].write({"state": "rejected"})  # melchor lost the receipt
        self.campaign.action_confirm_committee()
        self.assertEqual(self.campaign.state, "drawn")
        self.assertFalse(entries[0].king)
        self.assertEqual(entries[1].king, "gaspar")
        body = " ".join(self.campaign.message_ids.mapped("body"))
        self.assertIn("void", body.lower())
        self.assertIn(entries[0].reference, body)

    def test_only_void_kings_means_nothing_to_confirm(self):
        entries = self._closed_with_kings(1)
        entries.write({"state": "rejected"})
        with self.assertRaises(UserError):
            self.campaign.action_confirm_committee()
        self.assertEqual(self.campaign.state, "closed")
        self.assertEqual(entries.king, "melchor")  # nothing changed on failure

    # --- reset / anonymize --------------------------------------------
    def test_reset_returns_to_closed_and_keeps_kings(self):
        entries = self._closed_with_kings(3)
        self.campaign.action_confirm_committee()
        self.assertFalse(self.campaign.winner_entry_id)  # nothing to read
        self.campaign.action_reset_draw()
        self.assertEqual(self.campaign.state, "closed")
        self.assertFalse(self.campaign.drawn_by or self.campaign.drawn_at)
        self.assertEqual(entries.mapped("king"), list(KINGS))
        body = self.campaign.message_ids[0].body
        self.assertIn("RESET", body)
        for entry, king in zip(entries, KINGS, strict=False):
            self.assertIn(f"{king.capitalize()}: {entry.reference}", body)

    def test_reset_then_change_a_king_then_confirm_again(self):
        entries = self._closed_with_kings(4)
        self.campaign.action_confirm_committee()
        self.campaign.action_reset_draw()
        entries[0].action_clear_king()
        entries[3].action_set_king("melchor")
        self.campaign.action_confirm_committee()
        self.assertEqual(entries[3].king, "melchor")
        self.assertFalse(entries[0].king)

    def test_anonymize_keeps_the_kings(self):
        entries = self._closed_with_kings(6, kings=("melchor", "baltasar"))
        self.campaign.action_confirm_committee()
        self.campaign.action_anonymize_entries()
        for entry in entries[:2]:
            self.assertFalse(entry.anonymized)
            self.assertTrue(entry.email)
            self.assertTrue(entry.receipt_attachment_id)
            self.assertTrue(entry.king and entry.selected_by and entry.selected_at)
        for entry in entries[2:]:
            self.assertTrue(entry.anonymized)
            self.assertFalse(entry.email)

    def test_anonymize_all_wipes_kings_personal_data_but_keeps_the_audit(self):
        entries = self._closed_with_kings(2, kings=("melchor", "gaspar"))
        self.campaign.action_confirm_committee()
        self.campaign.action_anonymize_all()
        for entry in entries:
            self.assertTrue(entry.anonymized)
            self.assertTrue(entry.king and entry.selected_by and entry.selected_at)

    # --- views --------------------------------------------------------
    def test_king_buttons_are_admin_only_in_the_views(self):
        form = self.env.ref("website_raffle_campaign.raffle_entry_view_form")
        buttons = etree.fromstring(form.arch_db).xpath(
            "//button[starts-with(@name, 'action_set_king') or @name='action_clear_king']"
        )
        self.assertEqual(len(buttons), 4)  # three kings + clear
        for button in buttons:
            self.assertEqual(button.get("groups"), "base.group_system")
        campaign_form = self.env.ref(
            "website_raffle_campaign.raffle_campaign_view_form"
        )
        confirm = etree.fromstring(campaign_form.arch_db).xpath(
            "//button[@name='action_confirm_committee']"
        )
        self.assertEqual([b.get("groups") for b in confirm], ["base.group_system"])
        draw = etree.fromstring(campaign_form.arch_db).xpath(
            "//button[@name='action_draw']"
        )
        self.assertIn("winner_mode", draw[0].get("invisible"))
