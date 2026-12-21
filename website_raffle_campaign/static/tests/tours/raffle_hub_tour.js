import { registry } from "@web/core/registry";

function isShown(selector) {
    const el = document.querySelector(selector);
    return !!el && getComputedStyle(el).display !== "none";
}

function assertShown(shown, hidden) {
    if (!isShown(shown)) {
        throw new Error(`${shown} should be visible`);
    }
    for (const selector of hidden) {
        if (isShown(selector)) {
            throw new Error(`${selector} should be hidden`);
        }
    }
}

registry.category("web_tour.tours").add("raffle_hub_deep_link", {
    steps: () => [
        {
            // /sorteos#raffle-hub-b opens only that panel.
            trigger: ".o_raffle_hub.o_hub_js #raffle-hub-b.o_hub_active",
            run: () => assertShown("#raffle-hub-b", ["#raffle-hub-a"]),
        },
        {
            trigger: "a.o_raffle_hub_card[data-slug='hub-a']",
            run: "click",
        },
        {
            trigger: "#raffle-hub-a.o_hub_active",
            run: () => {
                assertShown("#raffle-hub-a", ["#raffle-hub-b"]);
                if (window.location.hash !== "#raffle-hub-a") {
                    throw new Error("the card did not set the fragment");
                }
            },
        },
        {
            // An unknown fragment selects nothing and breaks nothing.
            trigger: ".o_raffle_hub",
            run: () => {
                window.location.hash = "#nope";
            },
        },
        {
            trigger: ".o_raffle_hub.o_hub_js:not(:has(.o_hub_active))",
            run: () => assertShown(".o_raffle_hub_card", ["#raffle-hub-a", "#raffle-hub-b"]),
        },
    ],
});
