import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";

/**
 * Homepage strip of an open raffle campaign.
 *
 * The layout renders the strip at the top of <main>, outside ``#wrap`` and
 * hidden, because server-side it cannot see the sections of the page. On the
 * public site this moves it right after the first top-level section of
 * ``#wrap`` (the homepage hero) and then shows it. Without such a section it
 * is simply shown where it was rendered.
 *
 * Editor safety: ``#wrap`` is the page arch the website builder saves, so the
 * strip must never be inside it while the builder can serialize the page. The
 * builder (edit, translate and plain preview) always shows the site inside an
 * iframe, so the move only happens in a top-level window; inside an iframe the
 * strip is shown in its rendered place, outside ``#wrap``. As a second guard,
 * ``destroy`` (run whenever interactions are stopped, e.g. before switching to
 * edit mode) puts the strip back where it was rendered. This interaction is
 * registered for the public site only, so it never runs in edit mode.
 */
export class RaffleHomeStrip extends Interaction {
    static selector = ".o_raffle_home_strip";

    setup() {
        this.origin = null;
    }

    start() {
        const hero = this.canMove() ? this.findHero() : null;
        if (hero) {
            this.origin = {
                parent: this.el.parentElement,
                next: this.el.nextSibling,
            };
            hero.after(this.el);
        }
        this.el.classList.remove("d-none");
    }

    destroy() {
        if (this.origin && this.origin.parent.isConnected) {
            this.origin.parent.insertBefore(this.el, this.origin.next);
        }
        this.origin = null;
    }

    canMove() {
        const html = document.documentElement;
        return (
            window.self === window.top &&
            !html.dataset.edit_translations &&
            !document.body.classList.contains("editor_enable")
        );
    }

    findHero() {
        const wrap = document.getElementById("wrap");
        return wrap ? wrap.querySelector(":scope > section") : null;
    }
}

registry
    .category("public.interactions")
    .add("website_raffle_campaign.home_strip", RaffleHomeStrip);
