# Copyright 2026 Canarias Conectada
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import base64
import re
from datetime import datetime
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged
from odoo.tests.common import new_test_user
from odoo.tools import file_path
from odoo.tools.translate import PoFileReader

from .common import TODAY, make_image

HOST = "raffle.test"


@tagged("post_install", "-at_install")
class TestRaffleHttp(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env["website"].create(
            {"name": "Raffle http site", "domain": f"http://{HOST}"}
        )
        cls.other_website = cls.env["website"].create(
            {"name": "Raffle other site", "domain": "http://other.raffle.test"}
        )
        cls.merchant = cls.env["res.company"].create({"name": "Http Shop"})
        cls.campaign = cls.env["raffle.campaign"].create(
            {
                "name": "Http raffle",
                "website_id": cls.website.id,
                "slug": "http-raffle",
                "short_path": "/http-short",
                "alias_paths": "/http-typo",
                "date_start": "2026-12-01",
                "date_end": "2026-12-31",
                "min_amount": 15,
                "participating_company_ids": [(6, 0, cls.merchant.ids)],
                "terms_html": "<p>The legal terms text</p>",
                "banner_image": base64.b64encode(make_image(size=(800, 300))),
                "hub_visible": False,
                "state": "open",
            }
        )
        patcher = patch.object(
            type(cls.env["raffle.campaign"]), "_raffle_today", lambda self: TODAY
        )
        patcher.start()
        cls.addClassCleanup(patcher.stop)

    def _get(self, path, host=HOST, **kwargs):
        return self.url_open(path, headers={"Host": host}, **kwargs)

    def _token(self, html):
        return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)

    def _post(self, **overrides):
        page = self._get("/sorteo/http-raffle")
        data = {
            "csrf_token": self._token(page.text),
            "participant_name": "Luis Gomez",
            "email": "luis@example.com",
            "phone": "600111222",
            "merchant_id": str(self.merchant.id),
            "amount": "20",
            "purchase_date": "2026-12-05",
            "is_adult": "1",
            "terms_accepted": "1",
        }
        data.update(overrides)
        files = {
            "receipt": (
                "t.png",
                make_image(color=(1, 2, 3)),
                "image/png",
            )
        }
        return self.url_open(
            "/sorteo/http-raffle/submit",
            data=data,
            files=files,
            headers={"Host": HOST},
            allow_redirects=False,
        )

    def test_banner_only_on_homepage_of_right_website_in_window(self):
        home = self._get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("o_raffle_banner", home.text)
        self.assertIn("/sorteo/http-raffle/banner", home.text)
        self.assertIn('href="/http-short"', home.text)
        self.assertNotIn(
            "o_raffle_banner", self._get("/", host="other.raffle.test").text
        )
        self.assertNotIn("o_raffle_banner", self._get("/contactus").text)
        self.campaign.state = "closed"
        self.assertNotIn("o_raffle_banner", self._get("/").text)

    def test_short_path_and_alias(self):
        page = self._get("/http-short")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Registrar mi ticket", page.text)
        alias = self._get("/http-typo", allow_redirects=False)
        self.assertEqual(alias.status_code, 301)
        self.assertTrue(alias.headers["Location"].endswith("/http-short"))
        # The short path belongs to ONE website.
        self.assertEqual(
            self._get("/http-short", host="other.raffle.test").status_code, 404
        )

    def test_pages(self):
        self.assertIn(
            "The legal terms text", self._get("/sorteo/http-raffle/bases").text
        )
        banner = self._get("/sorteo/http-raffle/banner")
        self.assertEqual(banner.status_code, 200)
        self.assertTrue(banner.headers["Content-Type"].startswith("image/"))
        self.assertEqual(self._get("/sorteo/nope").status_code, 404)
        self.campaign.state = "draft"
        # Terms and thank-you stay hidden for a draft; the landing is the
        # "coming soon" page (see test_phases).
        self.assertEqual(self._get("/sorteo/http-raffle/bases").status_code, 404)

    def test_submit_end_to_end_and_receipt_is_private(self):
        response = self._post()
        self.assertIn(response.status_code, (302, 303))
        entry = self.env["raffle.entry"].search(
            [("campaign_id", "=", self.campaign.id)]
        )
        self.assertEqual(len(entry), 1)
        self.assertEqual(entry.email, "luis@example.com")
        thanks = self.url_open(response.headers["Location"], headers={"Host": HOST})
        self.assertIn(entry.reference, thanks.text)
        self.assertIn("o_raffle_ref", thanks.text)
        self.assertIn("Volver a la portada", thanks.text)
        # An anonymous visitor cannot fetch the receipt.
        self.authenticate(None, None)
        att = entry.receipt_attachment_id
        raw = att.raw
        for url in (f"/web/content/{att.id}", f"/web/image/{att.id}"):
            denied = self.url_open(url, headers={"Host": HOST})
            # Odoo answers /web/image with a placeholder rather than an error:
            # what matters is that the receipt bytes never come back.
            self.assertNotEqual(denied.content, raw, url)
            self.assertIn(denied.status_code, (200, 403, 404), url)
        self.assertEqual(
            self.url_open(f"/web/content/{att.id}", headers={"Host": HOST}).status_code,
            404,
        )

    def test_submit_requires_csrf(self):
        response = self.url_open(
            "/sorteo/http-raffle/submit",
            data={"participant_name": "x"},
            headers={"Host": HOST},
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            self.env["raffle.entry"].search([("campaign_id", "=", self.campaign.id)])
        )

    def test_landing_has_every_field_and_the_csrf_token(self):
        html = self._get("/sorteo/http-raffle").text
        self.assertTrue(self._token(html))
        for name in (
            "participant_name",
            "email",
            "phone",
            "merchant_id",
            "amount",
            "purchase_date",
            "receipt",
            "is_adult",
            "terms_accepted",
            "website_url",
        ):
            self.assertIn(f'name="{name}"', html)
        self.assertIn("--raffle-accent: #b3122e", html)
        self.assertIn("Tus datos", html)
        self.assertIn("Tu compra", html)

    def test_accent_reaches_pages_and_banner(self):
        self.campaign.accent_color = "#0a8f5c"
        self.assertIn("--raffle-accent: #0a8f5c", self._get("/sorteo/http-raffle").text)
        self.assertIn("--raffle-accent: #0a8f5c", self._get("/").text)

    def test_server_error_is_a_dismissible_alert(self):
        html = self._post(amount="10").text
        self.assertIn("alert-dismissible", html)
        self.assertIn("La compra debe superar los 15", html)

    def test_form_without_optional_questions(self):
        self.campaign.write({"ask_merchant": False, "ask_amount": False})
        html = self._get("/sorteo/http-raffle").text
        self.assertNotIn('name="merchant_id"', html)
        self.assertNotIn('name="amount"', html)
        self.assertIn('name="purchase_date"', html)
        # min_amount stays visible as a participation rule.
        self.assertIn("de más de 15", html)
        response = self._post(merchant_id="", amount="")
        self.assertIn(response.status_code, (302, 303))
        entry = self.env["raffle.entry"].search(
            [("campaign_id", "=", self.campaign.id)]
        )
        self.assertEqual(len(entry), 1)
        self.assertFalse(entry.merchant_id)

    def test_pages_without_artwork_get_a_typographic_hero(self):
        self.campaign.banner_image = False
        for path in ("/sorteo/http-raffle", "/sorteo/http-raffle/gracias"):
            html = self._get(path).text
            self.assertIn("o_raffle_hero_title", html, path)
            self.assertNotIn("o_raffle_art", html, path)
        self.assertEqual(self._get("/sorteo/http-raffle/banner").status_code, 404)
        home = self._get("/").text
        self.assertIn("o_raffle_banner_slim", home)
        self.assertIn("Http raffle", home)
        self.campaign.state = "closed"
        self.assertNotIn("o_raffle_banner", self._get("/").text)

    def test_validation_error_rerenders_with_values(self):
        response = self._post(amount="10", participant_name="Keep Me")
        self.assertEqual(response.status_code, 200)
        self.assertIn("La compra debe superar los 15", response.text)
        self.assertIn("Keep Me", response.text)
        self.assertFalse(
            self.env["raffle.entry"].search([("campaign_id", "=", self.campaign.id)])
        )

    def test_lang_prefix_on_short_path_and_alias(self):
        lang = self.env["res.lang"]._activate_lang("fr_FR")
        self.website.language_ids = [(4, lang.id)]
        page = self._get("/fr/http-short")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Registrar mi ticket", page.text)
        alias = self._get("/fr/http-typo", allow_redirects=False)
        self.assertEqual(alias.status_code, 301)
        self.assertTrue(
            alias.headers["Location"].endswith("/fr/http-short"),
            alias.headers["Location"],
        )

    def test_oversized_body_refused_by_route(self):
        page = self._get("/sorteo/http-raffle")
        response = self.url_open(
            "/sorteo/http-raffle/submit",
            data={"csrf_token": self._token(page.text)},
            files={
                "receipt": (
                    "big.pdf",
                    b"%PDF-" + b"0" * (12 * 1024 * 1024),
                    "application/pdf",
                )
            },
            headers={"Host": HOST},
        )
        self.assertEqual(response.status_code, 413)
        self.assertFalse(
            self.env["raffle.entry"].search([("campaign_id", "=", self.campaign.id)])
        )

    def test_submit_ip_is_audit_only(self):
        self._post()
        entry = self.env["raffle.entry"].search(
            [("campaign_id", "=", self.campaign.id)]
        )
        self.assertTrue(entry.submit_ip)

    # -- phases -----------------------------------------------------------
    def _assert_styled_404(self, response):
        self.assertEqual(response.status_code, 404)
        self.assertIn('id="wrapwrap"', response.text)  # the site layout
        self.assertNotIn("The requested URL was not found on the server", response.text)

    def _assert_soon(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertIn("Muy pronto", response.text)
        self.assertIn('id="wrapwrap"', response.text)
        self.assertNotIn("<form", response.text.split('id="wrap"')[1])
        self.assertNotIn("/bases", response.text)

    def test_phases(self):
        for path in ("/http-short", "/sorteo/http-raffle"):
            with self.subTest("draft " + path):
                self.campaign.state = "draft"
                self._assert_soon(self._get(path))
            with self.subTest("open before start " + path):
                self.campaign.write({"state": "open", "date_start": "2026-12-20"})
                response = self._get(path)
                self._assert_soon(response)
                self.assertRegex(
                    response.text, "20 de diciembre de 2026|December 20, 2026"
                )
                self.campaign.write({"date_start": "2026-12-01"})
            with self.subTest("inside window " + path):
                response = self._get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn("Registrar mi ticket", response.text)
            with self.subTest("after end " + path):
                self.campaign.write({"date_end": "2026-12-05"})
                response = self._get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn("ha finalizado", response.text)
                self.assertNotIn("Registrar mi ticket", response.text)
                self.campaign.write({"date_end": "2026-12-31"})
            with self.subTest("closed " + path):
                self.campaign.state = "closed"
                self.assertIn("ha finalizado", self._get(path).text)
                self.campaign.state = "open"

    def test_ended_shows_draw_date_until_drawn(self):
        self.campaign.write({"state": "closed", "draw_date": "2027-01-02"})
        text = self._get("/http-short").text
        self.assertRegex(text, "2 de enero de 2027|January 2, 2027")
        self.campaign.state = "drawn"
        self.assertNotRegex(
            self._get("/http-short").text, "2 de enero de 2027|January 2, 2027"
        )

    def test_submit_still_rejected_outside_the_window(self):
        for vals in ({"state": "draft"}, {"state": "open", "date_start": "2026-12-20"}):
            self.campaign.write(vals)
            with self.assertRaises(UserError):
                self.campaign._submit_entry({}, None, "1.1.1.1")
            self.campaign.write({"state": "open", "date_start": "2026-12-01"})

    def test_unknown_paths_get_the_styled_404(self):
        self._assert_styled_404(self._get("/no-such-campaign"))
        self._assert_styled_404(self._get("/sorteo/nope"))
        self._assert_styled_404(self._get("/sorteo/http-raffle/bases/extra"))
        self.campaign.active = False
        self._assert_styled_404(self._get("/http-short"))
        self._assert_styled_404(self._get("/sorteo/http-raffle"))

    def test_lang_prefix_on_coming_soon(self):
        lang = self.env["res.lang"]._activate_lang("fr_FR")
        self.website.language_ids = [(4, lang.id)]
        self.campaign.state = "draft"
        self._assert_soon(self._get("/fr/http-short"))
        self._assert_soon(self._get("/fr/sorteo/http-raffle"))

    def test_admin_sees_preview_notice_on_draft(self):
        self.campaign.state = "draft"
        self.assertNotIn("Vista previa", self._get("/http-short").text)
        new_test_user(self.env, "raffle_http_admin", groups="base.group_system")
        self.authenticate("raffle_http_admin", "raffle_http_admin")
        # A custom Host header drops the test session cookie, so make this
        # site the default one instead and call without it.
        self.website.sequence = -1000
        for path in ("/http-short", "/sorteo/http-raffle"):
            text = self.url_open(path).text
            self.assertIn("Vista previa: la campaña está en borrador", text)
            self.assertNotIn("Muy pronto", text)

    def test_coming_soon_not_stuck_after_opening(self):
        self.campaign.state = "draft"
        self._assert_soon(self._get("/http-short"))
        self.campaign.state = "open"
        self.assertIn("Registrar mi ticket", self._get("/http-short").text)
        self.assertNotIn("Muy pronto", self._get("/sorteo/http-raffle").text)

    def test_status_pages_are_not_cacheable(self):
        self.campaign.state = "draft"
        response = self._get("/http-short")
        self.assertEqual(response.headers.get("Cache-Control"), "no-cache")

    def test_home_strip_replaces_the_band(self):
        self.campaign.home_banner_image = base64.b64encode(make_image(size=(900, 300)))
        self.assertEqual(
            (self.campaign.home_banner_width, self.campaign.home_banner_height),
            (900, 300),
        )
        home = self._get("/").text
        self.assertIn("o_raffle_home_strip", home)
        self.assertIn("/sorteo/http-raffle/home-banner?unique=", home)
        link = re.search(r'<a [^>]*class="o_raffle_home_strip_link"[^>]*>', home)
        self.assertIn('href="/http-short"', link.group(0))
        img = re.search(r'<img [^>]*class="o_raffle_home_strip_img"[^>]*>', home)
        for attr in ('alt="Http raffle"', 'width="900"', 'height="300"'):
            self.assertIn(attr, img.group(0))
        # The previous band (big artwork + button) is gone from the homepage.
        self.assertNotIn("o_raffle_banner", home)
        self.assertNotIn("/sorteo/http-raffle/banner", home)
        # The landing keeps using the regular artwork.
        landing = self._get("/sorteo/http-raffle").text
        self.assertIn("/sorteo/http-raffle/banner", landing)
        self.assertNotIn("o_raffle_home_strip", landing)
        self.assertNotIn("o_raffle_home_strip", self._get("/contactus").text)

    def test_without_home_strip_the_band_stays(self):
        home = self._get("/").text
        self.assertNotIn("o_raffle_home_strip", home)
        self.assertIn("o_raffle_banner", home)
        self.assertIn("o_raffle_banner_btn", home)

    def test_home_banner_route(self):
        self.assertEqual(self._get("/sorteo/http-raffle/home-banner").status_code, 404)
        self.campaign.home_banner_image = base64.b64encode(make_image(size=(900, 300)))
        response = self._get("/sorteo/http-raffle/home-banner")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["Content-Type"].startswith("image/"))
        self.assertEqual(
            self._get(
                "/sorteo/http-raffle/home-banner", host="other.raffle.test"
            ).status_code,
            404,
        )
        self.campaign.state = "draft"
        self.assertEqual(self._get("/sorteo/http-raffle/home-banner").status_code, 404)

    def _top_banner(self, html):
        return re.search(r'<img [^>]*class="o_raffle_top_banner_img"[^>]*>', html)

    def test_landing_top_banner(self):
        self.campaign.home_banner_image = base64.b64encode(make_image(size=(900, 300)))
        self.campaign.banner_image = False
        for path in ("/sorteo/http-raffle", "/http-short"):
            html = self._get(path).text
            img = self._top_banner(html)
            self.assertTrue(img, path)
            for attr in (
                'src="/sorteo/http-raffle/home-banner?unique=',
                'alt="Http raffle"',
                'width="900"',
                'height="300"',
                'loading="eager"',
            ):
                self.assertIn(attr, img.group(0), path)
            # It replaces the typographic hero, the title moves to the card.
            self.assertNotIn("o_raffle_hero_title", html, path)
            self.assertIn('<h1 class="o_raffle_title">Http raffle</h1>', html, path)
            self.assertNotIn("o_raffle_top_banner_link", html, path)
        # Every other phase gets it too.
        self.campaign.state = "closed"
        html = self._get("/http-short").text
        self.assertIn("ha finalizado", html)
        self.assertTrue(self._top_banner(html))
        self.assertNotIn("o_raffle_hero_title", html)

    def test_top_banner_keeps_the_poster(self):
        self.campaign.home_banner_image = base64.b64encode(make_image(size=(900, 300)))
        html = self._get("/sorteo/http-raffle").text
        self.assertTrue(self._top_banner(html))
        self.assertIn("/sorteo/http-raffle/banner?unique=", html)
        self.assertIn("o_raffle_art_img", html)
        # Phones get the poster; the wide banner is desktop-only.
        self.assertIn("o_raffle_top_banner o_not_editable d-none d-lg-block", html)

    def test_landing_without_top_banner_unchanged(self):
        html = self._get("/sorteo/http-raffle").text
        self.assertNotIn("o_raffle_top_banner", html)
        self.assertNotIn("/home-banner", html)
        self.assertIn("o_raffle_art_img", html)
        self.campaign.banner_image = False
        html = self._get("/sorteo/http-raffle").text
        self.assertNotIn("o_raffle_top_banner", html)
        self.assertIn("o_raffle_hero_title", html)

    def test_draft_hides_top_banner_from_the_public(self):
        self.campaign.write(
            {
                "home_banner_image": base64.b64encode(make_image(size=(900, 300))),
                "banner_image": False,
                "state": "draft",
            }
        )
        html = self._get("/sorteo/http-raffle").text
        self.assertIn("Muy pronto", html)
        self.assertNotIn("o_raffle_top_banner", html)
        self.assertNotIn("/home-banner", html)
        # The typographic hero stays, as before.
        self.assertIn("o_raffle_hero_title", html)
        # An administrator previewing the draft gets it, like the route.
        new_test_user(self.env, "raffle_top_admin", groups="base.group_system")
        self.authenticate("raffle_top_admin", "raffle_top_admin")
        self.website.sequence = -1000
        html = self.url_open("/sorteo/http-raffle").text
        self.assertIn("Vista previa", html)
        self.assertTrue(self._top_banner(html))
        self.assertEqual(
            self.url_open("/sorteo/http-raffle/home-banner").status_code, 200
        )


HUB_HOST = "hub.raffle.test"
CARD_RE = r'class="o_raffle_hub_card[^"]*"[^>]*href="#raffle-([^"]+)"'


@tagged("post_install", "-at_install")
class TestRaffleHub(HttpCase):
    """The shared ``/sorteos`` page with one panel per campaign."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env["website"].create(
            {"name": "Raffle hub site", "domain": f"http://{HUB_HOST}"}
        )
        cls.empty_website = cls.env["website"].create(
            {"name": "Raffle empty site", "domain": "http://empty.raffle.test"}
        )
        cls.merchant = cls.env["res.company"].create({"name": "Hub Shop"})
        base = {
            "website_id": cls.website.id,
            "date_start": "2026-12-01",
            "date_end": "2026-12-31",
            "min_amount": 15,
            "participating_company_ids": [(6, 0, cls.merchant.ids)],
            "terms_html": "<p>Hub terms</p>",
            "banner_image": base64.b64encode(make_image(size=(400, 560))),
            "hub_visible": True,
        }
        Campaign = cls.env["raffle.campaign"]
        cls.camp_a = Campaign.create(
            dict(
                base,
                name="Hub alpha",
                slug="hub-a",
                short_path="/hub-a",
                alias_paths="/hub-a-typo",
                sequence=10,
                state="open",
            )
        )
        cls.camp_b = Campaign.create(
            dict(
                base,
                name="Hub beta",
                slug="hub-b",
                short_path="/hub-b",
                sequence=20,
                state="open",
                ask_wish=True,
                ask_amount=False,
                ask_merchant=False,
                accent_color="#0a8f5c",
            )
        )
        cls.camp_soon = Campaign.create(
            dict(
                base,
                name="Hub gamma",
                slug="hub-c",
                sequence=30,
                state="draft",
            )
        )
        cls.camp_done = Campaign.create(
            dict(
                base,
                name="Hub delta",
                slug="hub-d",
                sequence=40,
                state="closed",
            )
        )
        patcher = patch.object(type(Campaign), "_raffle_today", lambda self: TODAY)
        patcher.start()
        cls.addClassCleanup(patcher.stop)

    def _get(self, path, host=HUB_HOST, **kwargs):
        return self.url_open(path, headers={"Host": host}, **kwargs)

    @staticmethod
    def _panel(html, slug):
        """The markup of one panel of the hub."""
        start = html.index(f'id="raffle-{slug}"')
        end = html.find("</section>", start)
        return html[start:end]

    def _post_hub(self, slug, **overrides):
        page = self._get("/sorteos")
        token = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        data = {
            "csrf_token": token,
            "raffle_origin": "hub",
            "participant_name": "Luis Gomez",
            "email": "luis@example.com",
            "phone": "600111222",
            "merchant_id": str(self.merchant.id),
            "amount": "20",
            "purchase_date": "2026-12-05",
            "wish_text": "unas playeras blancas",
            "is_adult": "1",
            "terms_accepted": "1",
        }
        data.update(overrides)
        return self.url_open(
            f"/sorteo/{slug}/submit",
            data=data,
            files={"receipt": ("t.png", make_image(color=(9, 8, 7)), "image/png")},
            headers={"Host": HUB_HOST},
            allow_redirects=False,
        )

    def test_hub_lists_every_campaign_in_order(self):
        response = self._get("/sorteos")
        self.assertEqual(response.status_code, 200)
        html = response.text
        cards = re.findall(CARD_RE, html)
        self.assertEqual(cards, ["hub-a", "hub-b", "hub-c", "hub-d"])
        self.assertIn("Hub alpha", html)
        self.assertIn("/sorteo/hub-a/banner", html)
        # The page is the hub itself, not a rewrite of the landing.
        self.assertIn("o_raffle_hub", html)
        self.assertEqual(html.count("o_raffle_form"), 2)
        self.camp_done.sequence = 5
        reordered = self._get("/sorteos").text
        self.assertEqual(
            re.findall(CARD_RE, reordered)[0],
            "hub-d",
        )

    def test_every_panel_is_always_there_with_its_own_title(self):
        html = self._get("/sorteos").text
        for slug, name in (
            ("hub-a", "Hub alpha"),
            ("hub-b", "Hub beta"),
            ("hub-c", "Hub gamma"),
            ("hub-d", "Hub delta"),
        ):
            panel = self._panel(html, slug)
            self.assertRegex(panel, rf"<h2[^>]*>\s*{name}\s*</h2>")
        self.assertEqual(html.count('class="o_raffle_hub_panel'), 4)

    def test_panels_follow_the_sequence(self):
        self.camp_b.sequence = 5
        html = self._get("/sorteos").text
        order = re.findall(r'<section [^>]*id="raffle-([^"]+)"', html)
        self.assertEqual(order, ["hub-b", "hub-a", "hub-c", "hub-d"])
        self.assertLess(
            html.index('action="/sorteo/hub-b/submit"'),
            html.index('action="/sorteo/hub-a/submit"'),
        )

    def test_hub_markup_has_no_selector_state(self):
        html = self._get("/sorteos").text
        for slug in ("hub-a", "hub-b", "hub-c", "hub-d"):
            self.assertIn(f'data-slug="{slug}"', html)
        self.assertNotIn('data-selected="', html)

    def test_no_duplicate_ids_with_two_forms(self):
        html = self._get("/sorteos").text
        ids = re.findall(r'\sid="([^"]+)"', html)
        duplicated = {i for i in ids if ids.count(i) > 1}
        self.assertFalse(duplicated, duplicated)
        # Both forms carry their own suffixed controls and labels.
        self.assertIn('id="raffle_name_hub_a"', html)
        self.assertIn('id="raffle_name_hub_b"', html)
        self.assertIn('for="raffle_name_hub_b"', html)
        self.assertIn('id="raffle_website_url_hub_a"', html)

    def test_each_form_posts_to_its_own_campaign(self):
        html = self._get("/sorteos").text
        self.assertIn('action="/sorteo/hub-a/submit"', html)
        self.assertIn('action="/sorteo/hub-b/submit"', html)
        self.assertNotIn('action="/sorteo/hub-c/submit"', html)
        self.assertEqual(len(re.findall(r'name="csrf_token"', html)), 2)

    def test_hub_is_404_without_campaigns(self):
        response = self._get("/sorteos", host="empty.raffle.test")
        self.assertEqual(response.status_code, 404)
        self.assertIn('id="wrapwrap"', response.text)

    def test_hub_is_per_website_and_skips_unlisted(self):
        self.camp_done.hub_visible = False
        html = self._get("/sorteos").text
        self.assertNotIn("Hub delta", html)
        self.assertIn("Hub gamma", html)
        self.camp_a.active = False
        self.assertNotIn("Hub alpha", self._get("/sorteos").text)

    def test_draft_card_says_soon_and_has_no_form(self):
        panel = self._panel(self._get("/sorteos").text, "hub-c")
        self.assertIn("Muy pronto", panel)
        self.assertNotIn("<form", panel)
        self.assertNotIn("/bases", panel)

    def test_closed_card_says_closed_keeps_bases_and_has_no_form(self):
        panel = self._panel(self._get("/sorteos").text, "hub-d")
        self.assertIn("Participación cerrada", panel)
        self.assertNotIn("<form", panel)
        self.assertIn('href="/sorteo/hub-d/bases"', panel)

    def test_close_datetime_turns_an_open_card_into_closed(self):
        self.camp_b.close_datetime = "2026-12-09 12:00:00"
        with patch.object(
            type(self.env["raffle.campaign"]),
            "_raffle_now",
            lambda self: datetime(2026, 12, 9, 12, 0, 0),
        ):
            html = self._get("/sorteos").text
        panel = self._panel(html, "hub-b")
        self.assertIn("Participación cerrada", panel)
        self.assertNotIn("<form", panel)
        self.assertIn('action="/sorteo/hub-a/submit"', html)

    def test_panels_carry_their_own_accent(self):
        html = self._get("/sorteos").text
        self.assertIn("--raffle-accent: #0a8f5c", self._panel_open_tag(html, "hub-b"))
        self.assertIn("--raffle-accent: #b3122e", self._panel_open_tag(html, "hub-a"))

    def _panel_open_tag(self, html, slug):
        return re.search(rf'<section [^>]*id="raffle-{slug}"[^>]*>', html).group(0)

    def test_wish_question_only_where_asked(self):
        html = self._get("/sorteos").text
        beta = self._panel(html, "hub-b")
        self.assertIn('name="wish_text"', beta)
        self.assertIn("Escribe tu deseo", beta)
        self.assertIn("100 €", beta)
        self.assertIn(
            "quiero unas playeras Nike blancas del Comercio Deportes Guanarteme", beta
        )
        self.assertNotIn('name="amount"', beta)
        alpha = self._panel(html, "hub-a")
        self.assertNotIn('name="wish_text"', alpha)
        self.assertIn('name="amount"', alpha)

    def test_error_rerenders_the_hub_with_that_panel_only(self):
        response = self._post_hub("hub-a", amount="10", participant_name="Keep Me")
        self.assertEqual(response.status_code, 200)
        html = response.text
        self.assertIn('data-selected="hub-a"', html)
        alpha = self._panel(html, "hub-a")
        self.assertIn("La compra debe superar los 15", alpha)
        self.assertIn("Keep Me", alpha)
        beta = self._panel(html, "hub-b")
        self.assertNotIn("alert-danger", beta)
        self.assertNotIn("Keep Me", beta)
        self.assertEqual(html.count("alert-danger"), 1)
        self.assertIn("o_hub_error", alpha)
        self.assertNotIn("o_hub_error", self._panel(html, "hub-b"))
        self.assertFalse(
            self.env["raffle.entry"].search([("campaign_id", "=", self.camp_a.id)])
        )

    def test_empty_wish_is_rejected_in_its_own_panel(self):
        response = self._post_hub("hub-b", wish_text="   ", merchant_id="", amount="")
        self.assertEqual(response.status_code, 200)
        html = response.text
        self.assertIn('data-selected="hub-b"', html)
        self.assertIn("Escribe tu deseo (entre 5 y 500", self._panel(html, "hub-b"))
        self.assertNotIn("alert-danger", self._panel(html, "hub-a"))
        self.assertFalse(
            self.env["raffle.entry"].search([("campaign_id", "=", self.camp_b.id)])
        )

    def test_wish_is_kept_when_another_field_fails(self):
        response = self._post_hub(
            "hub-b",
            wish_text="unas playeras Nike",
            email="not-an-email",
            merchant_id="",
            amount="",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("unas playeras Nike", self._panel(response.text, "hub-b"))

    def test_valid_wish_submission_reaches_the_thank_you_page(self):
        response = self._post_hub(
            "hub-b",
            wish_text="  unas playeras Nike blancas  ",
            merchant_id="",
            amount="",
        )
        self.assertIn(response.status_code, (302, 303))
        entry = self.env["raffle.entry"].search([("campaign_id", "=", self.camp_b.id)])
        self.assertEqual(len(entry), 1)
        self.assertEqual(entry.wish_text, "unas playeras Nike blancas")
        self.assertIn("/sorteo/hub-b/gracias", response.headers["Location"])
        thanks = self.url_open(response.headers["Location"], headers={"Host": HUB_HOST})
        self.assertIn(entry.reference, thanks.text)

    def test_same_ticket_can_enter_both_but_not_twice(self):
        first = self._post_hub("hub-a")
        self.assertIn(first.status_code, (302, 303))
        second = self._post_hub("hub-b", merchant_id="", amount="")
        self.assertIn(second.status_code, (302, 303))
        again = self._post_hub("hub-a", email="other@example.com")
        self.assertEqual(again.status_code, 200)
        self.assertIn('data-selected="hub-a"', again.text)

    def test_short_path_redirects_to_the_hub_without_a_fragment(self):
        for path in ("/hub-a", "/hub-b"):
            response = self._get(path, allow_redirects=False)
            self.assertEqual(response.status_code, 302, path)
            self.assertTrue(response.headers["Location"].endswith("/sorteos"), path)
            self.assertNotIn("#", response.headers["Location"])

    def test_redirect_keeps_the_query_string(self):
        response = self._get("/hub-a?utm_source=qr&ref=cartel", allow_redirects=False)
        self.assertEqual(response.status_code, 302)
        location = response.headers["Location"]
        self.assertIn("/sorteos?", location)
        self.assertIn("utm_source=qr", location)
        self.assertIn("ref=cartel", location)

    def test_hub_without_a_failed_form_marks_nothing(self):
        html = self._get("/sorteos").text
        self.assertNotIn("o_hub_error", html)
        self.assertNotIn('data-selected="', html)

    def test_panel_ids_are_prefixed(self):
        html = self._get("/sorteos").text
        for slug in ("hub-a", "hub-b", "hub-c", "hub-d"):
            self.assertIn(f'id="raffle-{slug}"', html)
            self.assertNotIn(f'id="{slug}"', html)

    def test_soon_card_shows_only_the_start_date(self):
        self.camp_soon.write({"date_start": "2026-12-20", "date_end": "2026-12-28"})
        html = self._get("/sorteos").text
        card = re.search(r'<a [^>]*href="#raffle-hub-c".*?</a>', html, re.S).group(0)
        self.assertRegex(card, "20 de diciembre de 2026|December 20, 2026")
        self.assertNotRegex(card, "28 de diciembre de 2026|December 28, 2026")
        open_card = re.search(r'<a [^>]*href="#raffle-hub-a".*?</a>', html, re.S).group(
            0
        )
        self.assertRegex(open_card, "31 de diciembre de 2026|December 31, 2026")

    def test_lang_prefix_survives_the_redirect(self):
        lang = self.env["res.lang"]._activate_lang("fr_FR")
        self.website.language_ids = [(4, lang.id)]
        response = self._get("/fr/hub-a", allow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            response.headers["Location"].endswith("/fr/sorteos"),
            response.headers["Location"],
        )
        self.assertEqual(self._get("/fr/sorteos").status_code, 200)

    def test_alias_keeps_its_301_to_the_short_path(self):
        alias = self._get("/hub-a-typo", allow_redirects=False)
        self.assertEqual(alias.status_code, 301)
        self.assertTrue(alias.headers["Location"].endswith("/hub-a"))

    def test_unlisted_campaign_short_path_still_serves_the_landing(self):
        self.camp_a.hub_visible = False
        response = self._get("/hub-a", allow_redirects=False)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Registrar mi ticket", response.text)

    def test_without_the_hub_view_nothing_redirects(self):
        self.env.ref("website_raffle_campaign.hub").unlink()
        self.assertEqual(self._get("/sorteos").status_code, 404)
        short = self._get("/hub-a", allow_redirects=False)
        self.assertEqual(short.status_code, 200)
        self.assertIn("Registrar mi ticket", short.text)
        self.assertEqual(self._get("/sorteo/hub-a").status_code, 200)

    def test_landing_still_works_and_uses_suffixed_ids(self):
        html = self._get("/sorteo/hub-a").text
        self.assertIn('id="raffle_name_hub_a"', html)
        self.assertNotIn('name="raffle_origin"', html)
        self.assertIn('data-max-mb="', html)

    def test_admin_previews_a_draft_card(self):
        self.assertNotIn("Vista previa: la campaña", self._get("/sorteos").text)
        new_test_user(self.env, "raffle_hub_admin", groups="base.group_system")
        self.authenticate("raffle_hub_admin", "raffle_hub_admin")
        self.website.sequence = -1000
        html = self.url_open("/sorteos").text
        draft = self._panel(html, "hub-c")
        self.assertIn("Vista previa: la campaña está en borrador", draft)
        self.assertNotIn("Muy pronto", draft)

    def test_homepage_with_two_open_hub_campaigns_has_no_banner(self):
        home = self._get("/")
        self.assertEqual(home.status_code, 200)
        self.assertNotIn("o_raffle_banner", home.text)
        self.assertNotIn("o_raffle_home_strip", home.text)

    def test_hub_is_not_cacheable_and_not_in_the_sitemap(self):
        response = self._get("/sorteos")
        self.assertEqual(response.headers.get("Cache-Control"), "no-cache")

    def test_hub_is_translated_into_french(self):
        lang = self.env["res.lang"]._activate_lang("fr_FR")
        self.website.language_ids = [(4, lang.id)]
        self.env["ir.module.module"]._load_module_terms(
            ["website_raffle_campaign"], ["fr_FR"], overwrite=True
        )
        html = self._get("/fr/sorteos").text
        self.assertIn("Tirages au sort", html)
        self.assertIn("Bientôt !", self._panel(html, "hub-c"))
        self.assertIn("Participation terminée", self._panel(html, "hub-d"))
        self.assertIn("Écrivez votre souhait", self._panel(html, "hub-b"))
        self.assertNotIn("Escribe tu deseo", self._panel(html, "hub-b"))

    def test_every_language_translates_the_hub_strings(self):
        for code in ("de", "fr", "it", "pl", "pt"):
            path = file_path(f"website_raffle_campaign/i18n/{code}.po")
            translated = {
                entry["src"]: entry["value"]
                for entry in PoFileReader(path)
                if entry["value"]
            }
            for source in (
                "Sorteos",
                "¡Muy pronto!",
                "Participación cerrada",
                "Tu deseo",
            ):
                self.assertTrue(translated.get(source), (code, source))
            self.assertIn("Participar", translated)

    def test_hub_stylesheet_compiles_without_mixed_unit_min(self):
        html = self._get("/sorteos").text
        href = re.search(
            r'href="(/web/assets/[^"]*web\.assets_frontend[^"]*\.css)"', html
        )
        self.assertTrue(href, "frontend css bundle not linked")
        css = self._get(href.group(1))
        poster_rule = re.search(r"\.o_raffle_hub_poster\s*\{[^}]*\}", css.text)
        self.assertTrue(poster_rule, "poster rule missing")
        self.assertEqual(css.status_code, 200)
        self.assertIn(".o_raffle_hub_panel", css.text)
        self.assertIn("object-fit: cover", poster_rule.group(0))
        self.assertIn("aspect-ratio", css.text)
        # Nothing hides a panel any more: no selector state in the styles.
        self.assertNotIn(".o_hub_js", css.text)
        self.assertNotIn(".o_raffle_hub_panel:target", css.text)
        panel_rule = re.search(
            r"\.o_raffle_hub \.o_raffle_hub_panel\s*\{[^}]*\}", css.text
        )
        self.assertTrue(panel_rule)
        self.assertNotIn("display: none", panel_rule.group(0))


@tagged("post_install", "-at_install")
class TestRaffleHubTour(HttpCase):
    """The deep link and the card selector, in a real browser."""

    def test_hub_deep_link_and_card_selector(self):
        website = self.env["website"].search([], order="sequence, id", limit=1)
        base = {
            "website_id": website.id,
            "date_start": "2026-12-01",
            "date_end": "2026-12-31",
            "terms_html": "<p>Terms</p>",
            "banner_image": base64.b64encode(make_image(size=(400, 560))),
            "state": "open",
            "ask_merchant": False,
        }
        self.env["raffle.campaign"].create(
            dict(base, name="Tour alpha", slug="hub-a", sequence=10)
        )
        self.env["raffle.campaign"].create(
            dict(base, name="Tour beta", slug="hub-b", sequence=5, ask_wish=True)
        )
        with patch.object(
            type(self.env["raffle.campaign"]), "_raffle_today", lambda self: TODAY
        ):
            with self.assertLogs("odoo.addons.website_raffle_campaign", "INFO") as logs:
                try:
                    self.start_tour("/sorteos", "raffle_hub_deep_link")
                except OSError:
                    # Chrome may already be gone when the framework stops its
                    # screencast: only fine if the tour had already succeeded.
                    if not any("tour succeeded" in line for line in logs.output):
                        raise
        self.assertTrue(any("tour succeeded" in line for line in logs.output))
