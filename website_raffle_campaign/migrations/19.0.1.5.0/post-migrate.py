# Copyright 2026 Canarias Conectada
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""19.0.1.5.0: new columns (hub_visible, sequence, ask_wish, close_datetime,
wish_text) arrive with their defaults from the ORM, so nothing needs filling.

This step only REPORTS the counts so the upgrade log shows what the new
``hub_visible`` default did. It deliberately never writes: the state and the
website of a running campaign (the Ticketaso) are not ours to touch here.
"""

import logging

_logger = logging.getLogger("odoo.upgrade.website_raffle_campaign")


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        SELECT count(*),
               count(*) FILTER (WHERE hub_visible),
               count(*) FILTER (WHERE state = 'open')
          FROM raffle_campaign
        """
    )
    total, hub, opened = cr.fetchone()
    _logger.info(
        "raffle 19.0.1.5.0: campaigns=%s hub_visible=%s open=%s (read only)",
        total,
        hub,
        opened,
    )
