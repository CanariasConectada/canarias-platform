# Copyright 2026 Canarias Conectada
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""19.0.1.6.0: committee winners (winner_mode, king, selected_by, selected_at).

The new columns arrive with their ORM defaults (every campaign stays
``random``), so nothing needs filling. This step only REPORTS the counts for
the upgrade log. It never writes: a running campaign (the Ticketaso) keeps
its state, website and way of choosing the winner.
"""

import logging

_logger = logging.getLogger("odoo.upgrade.website_raffle_campaign")


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        SELECT count(*),
               count(*) FILTER (WHERE winner_mode = 'committee'),
               count(*) FILTER (WHERE winner_mode = 'random')
          FROM raffle_campaign
        """
    )
    total, committee, rand = cr.fetchone()
    cr.execute("SELECT count(*) FROM raffle_entry WHERE king IS NOT NULL")
    kings = cr.fetchone()[0]
    _logger.info(
        "raffle 19.0.1.6.0: campaigns=%s random=%s committee=%s kings=%s (read only)",
        total,
        rand,
        committee,
        kings,
    )
