import { registry } from "@web/core/registry";

function isShown(selector) {
    const el = document.querySelector(selector);
    return !!el && getComputedStyle(el).display !== "none" && el.offsetHeight > 0;
}

function assertShown(...selectors) {
    for (const selector of selectors) {
        if (!isShown(selector)) {
            throw new Error(`${selector} should be visible`);
        }
    }
}

registry.category("web_tour.tours").add("raffle_hub_deep_link", {
    steps: () => [
        {
            // Both forms are on the page at once, the first by sequence on top.
            trigger: ".o_raffle_hub #raffle-hub-b form.o_raffle_form",
            run: () => {
                assertShown("#raffle-hub-a", "#raffle-hub-b");
                const a = document.querySelector("#raffle-hub-a").getBoundingClientRect();
                const b = document.querySelector("#raffle-hub-b").getBoundingClientRect();
                if (b.top >= a.top) {
                    throw new Error("hub-b has the lower sequence and must come first");
                }
            },
        },
        {
            // A card is only an index: it scrolls, nothing is hidden.
            trigger: "a.o_raffle_hub_card[data-slug='hub-a']",
            run: "click",
        },
        {
            trigger: "#raffle-hub-a form.o_raffle_form",
            run: () => {
                if (window.location.hash !== "#raffle-hub-a") {
                    throw new Error("the card did not set the fragment");
                }
                assertShown("#raffle-hub-a", "#raffle-hub-b");
            },
        },
    ],
});
