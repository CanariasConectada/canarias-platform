import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";

/**
 * Raffles page (/sorteos): shows the panel of the campaign named by the URL
 * fragment (``/sorteos#raffle-reyes-magos``) and follows ``hashchange``. A panel the
 * server selected (``data-selected``, after a validation error) is the
 * fallback when the URL names none. An unknown fragment selects nothing.
 *
 * The root gets ``o_hub_js`` so the no-JavaScript ``:target`` CSS rules step
 * aside; the cards are plain ``#slug`` links, which also scroll to the panel.
 */
// Panel ids (and fragments) are ``raffle-<slug>``: no clash with theme ids.
const PANEL_PREFIX = "raffle-";

export class RaffleHub extends Interaction {
    static selector = ".o_raffle_hub";
    dynamicContent = {
        _root: {
            "t-att-class": () => ({ o_hub_js: true }),
        },
        _window: {
            "t-on-hashchange": this.onHashChange,
        },
        ".o_raffle_hub_panel": {
            "t-att-class": (el) => ({ o_hub_active: el.dataset.slug === this.active }),
        },
        ".o_raffle_hub_card": {
            "t-att-class": (el) => ({ o_hub_active: el.dataset.slug === this.active }),
            "t-att-aria-current": (el) => (el.dataset.slug === this.active ? "true" : null),
        },
    };

    setup() {
        this.slugs = [...this.el.querySelectorAll(".o_raffle_hub_panel")].map(
            (panel) => panel.dataset.slug
        );
        const selected = this.el.dataset.selected;
        // No fragment: the panel the server selected, if any.
        this.active =
            this.hashSlug() ||
            (!window.location.hash && this.slugs.includes(selected) ? selected : null);
    }

    start() {
        // A form that failed validation comes back on its own URL, without a
        // fragment: bring the server-selected panel into view.
        if (this.active && !window.location.hash) {
            const panel = this.el.querySelector(`.o_raffle_hub_panel[data-slug="${this.active}"]`);
            panel?.scrollIntoView({ block: "start" });
        }
    }

    /**
     * @returns {string|null} the slug named by the URL fragment, if it is one
     */
    hashSlug() {
        let slug = window.location.hash.slice(1);
        if (!slug.startsWith(PANEL_PREFIX)) {
            return null;
        }
        slug = slug.slice(PANEL_PREFIX.length);
        try {
            slug = decodeURIComponent(slug);
        } catch {
            return null;
        }
        return this.slugs.includes(slug) ? slug : null;
    }

    onHashChange() {
        this.active = this.hashSlug();
    }
}

registry.category("public.interactions").add("website_raffle_campaign.raffle_hub", RaffleHub);
