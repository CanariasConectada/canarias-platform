import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";

/**
 * Raffles page (/sorteos): every campaign panel is always visible, the cards on
 * top are plain ``#raffle-<slug>`` anchors. The only job left is the page that
 * comes back after a form failed validation (``data-selected``, no fragment in
 * that URL): bring the panel of that form into view.
 */
export class RaffleHub extends Interaction {
    static selector = ".o_raffle_hub[data-selected]";

    start() {
        const slug = this.el.dataset.selected;
        if (slug && !window.location.hash) {
            const panel = this.el.querySelector(`.o_raffle_hub_panel[data-slug="${slug}"]`);
            panel?.scrollIntoView({ block: "start" });
        }
    }
}

registry.category("public.interactions").add("website_raffle_campaign.raffle_hub", RaffleHub);
