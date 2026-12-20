"""Browser interaction, validation, security, and design tests for scripts/quote_review/index.html."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright

DIR = Path(__file__).resolve().parent
INDEX_HTML = DIR / "index.html"
EXAMPLE_JSON = DIR / "example_report.json"

BANNED_WORDS = re.compile(r"\b(?:ai-powered|smart|magic|seamless(?:ly)?|insights?|supercharge|unlock)\b", re.I)


def _srgb_channel(c: int) -> float:
    s = c / 255.0
    return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4


def _contrast_ratio(hex_a: str, hex_b: str) -> float:
    def lum(h: str) -> float:
        h = h.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return 0.2126 * _srgb_channel(r) + 0.7152 * _srgb_channel(g) + 0.0722 * _srgb_channel(b)

    la, lb = lum(hex_a), lum(hex_b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _upload_json(page: Page, name: str, payload: Any) -> None:
    if isinstance(payload, bytes):
        raw = payload
    elif isinstance(payload, str):
        raw = payload.encode("utf-8")
    else:
        raw = json.dumps(payload).encode("utf-8")
    page.locator("#report-file-input").set_input_files({"name": name, "mimeType": "application/json", "buffer": raw})


class QuoteReviewStaticTests(unittest.TestCase):
    def test_static_security_offline_and_design_rules(self) -> None:
        html = INDEX_HTML.read_text(encoding="utf-8")
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        for forbidden in (
            "innerHTML",
            "outerHTML",
            "insertAdjacentHTML",
            "document.write",
            "eval(",
            "new Function",
            "localStorage",
            "sessionStorage",
            "indexedDB",
            "document.cookie",
            "fetch(",
            "XMLHttpRequest",
            "WebSocket",
            "sendBeacon",
            "parseFloat(",
            "parseInt(",
            "Number(",
        ):
            self.assertNotIn(forbidden, html, f"Forbidden construct found: {forbidden}")

        self.assertIsNone(BANNED_WORDS.search(html))
        self.assertNotIn("\u2014", html)
        self.assertNotIn("\u2026", html)
        self.assertNotIn("...", html)

        palettes = {
            "light": {
                "ground": "#F5F5F0",
                "raised": "#FFFFFF",
                "edge": "#84877F",
                "ink": "#121417",
                "ink_soft": "#525962",
                "ink_faint": "#606873",
                "signal": "#C2410C",
                "on_signal": "#FFFFFF",
            },
            "dark": {
                "ground": "#0D0F12",
                "raised": "#16191F",
                "edge": "#646C78",
                "ink": "#F1F3F6",
                "ink_soft": "#9AA3B0",
                "ink_faint": "#858F9D",
                "signal": "#FF9F10",
                "on_signal": "#0D0F12",
            },
        }
        for name, p in palettes.items():
            for fg in ("ink", "ink_soft", "ink_faint", "signal"):
                for bg in ("ground", "raised"):
                    self.assertGreaterEqual(_contrast_ratio(p[fg], p[bg]), 4.5, f"{name}: {fg} on {bg}")
            self.assertGreaterEqual(_contrast_ratio(p["on_signal"], p["signal"]), 4.5, f"{name}: on_signal on signal")
            self.assertGreaterEqual(_contrast_ratio(p["edge"], p["ground"]), 3.0, f"{name}: edge on ground")
            self.assertGreaterEqual(_contrast_ratio(p["edge"], p["raised"]), 3.0, f"{name}: edge on raised")


class QuoteReviewBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._pw = sync_playwright().start()
        cls._browser = cls._pw.chromium.launch()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._browser.close()
        cls._pw.stop()

    def _open(self, *, width: int = 1280, height: int = 800, color_scheme: str = "light"):
        context = self._browser.new_context(
            viewport={"width": width, "height": height},
            color_scheme=color_scheme,
            accept_downloads=True,
        )
        page = context.new_page()
        net: list[str] = []
        errs: list[str] = []
        page.on("request", lambda r: net.append(r.url) if not r.url.startswith(("file://", "blob:")) else None)
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        page.goto(INDEX_HTML.as_uri())
        return context, page, net, errs

    def test_full_review_flow_and_export(self) -> None:
        context, page, net, errs = self._open()
        try:
            self.assertEqual(page.locator(".btn-primary:visible").count(), 1)
            self.assertEqual(page.locator("#header-facts").inner_text(), "No report loaded")

            page.locator("#report-file-input").set_input_files(str(EXAMPLE_JSON))
            self.assertTrue(page.locator("#workspace").is_visible())
            self.assertEqual(page.locator(".btn-primary:visible").count(), 1)
            facts = page.locator("#header-facts").inner_text()
            self.assertIn("example_report.json", facts)
            self.assertIn("5 items", facts)
            self.assertIn("5 unresolved", facts)

            # USB-C Dock: calculated lowest separated from user decision.
            detail = page.locator("#detail-pane").inner_text()
            self.assertIn("Calculated lowest: B (134.50 USD)", detail)
            self.assertIn("Not decided yet", detail)

            # Override calculated lowest with offer 3:2 (C) and write reason.
            page.locator("tr[data-offer-id='3:2'] button:has-text('Choose offer')").click()
            self.assertIn("overrides the report's calculated lowest (2:3)", page.locator("#detail-pane").inner_text())
            page.locator("#decision-reason-input").fill("Supplier C guarantees 2-day local delivery")

            # Monitor tie: no winner, no recommendation, export blocked without reason.
            page.locator(".rail-item-btn[data-item='27-inch Monitor']").click()
            mon_text = page.locator("#detail-pane").inner_text()
            self.assertIn("No calculated winner (tie)", mon_text)
            self.assertIn("No supplier is recommended", mon_text)
            self.assertNotIn("Calculated lowest", mon_text)

            page.locator("tr[data-offer-id='2:4'] button:has-text('Choose offer')").click()
            page.locator("#btn-export-decisions").click()
            self.assertTrue(page.locator("#problem-banner").is_visible())
            self.assertIn("27-inch Monitor: missing decision reason.", page.locator("#problem-details").inner_text())

            # Provide reason and flag discrepancy on offer 1:4.
            page.locator("#decision-reason-input").fill("Free shipping with equivalent landed total")
            page.locator("tr[data-offer-id='1:4'] button:has-text('Flag')").click()
            self.assertEqual(page.locator("#flag-target-select").input_value(), "1:4")
            page.locator("#flag-note-input").fill("Confirm whether shipping includes liftgate fee")
            page.locator("#btn-add-flag").click()
            self.assertIn("Confirm whether shipping includes liftgate fee", page.locator("#detail-pane").inner_text())

            # Keyboard (exact contract example) + drill into source + Esc restores focus.
            page.locator(".rail-item-btn[data-item='Keyboard']").click()
            kb_text = page.locator("#detail-pane").inner_text()
            self.assertIn("No calculated winner (single offer)", kb_text)
            for amount in ("12.50 USD", "3.00 USD", "1.00 USD", "29.00 USD"):
                self.assertIn(amount, kb_text)
            src_btn = page.locator("tr[data-offer-id='1:2'] .source-link-btn")
            src_btn.click()
            self.assertTrue(page.locator("#inspector-backdrop").is_visible())
            insp_text = page.locator("#inspector-body").inner_text()
            self.assertIn("A.csv", insp_text)
            self.assertIn("Row 2", insp_text)
            self.assertIn("1:2", insp_text)
            page.keyboard.press("Escape")
            self.assertFalse(page.locator("#inspector-backdrop").is_visible())
            self.assertTrue(src_btn.evaluate("el => el === document.activeElement"))

            # Defer invalid item (HDMI Cable Pack) with reason.
            page.locator(".rail-item-btn[data-item='HDMI Cable Pack']").click()
            self.assertIn("No calculated winner (invalid)", page.locator("#detail-pane").inner_text())
            page.locator("#btn-defer-item").click()
            page.locator("#decision-reason-input").fill("Waiting for corrected CSV without percentage tax")

            # Filter checks: Unresolved (2), Flagged (1), Decided (3).
            page.locator("button[data-filter='unresolved']").click()
            self.assertEqual(page.locator(".rail-item-btn").count(), 2)
            page.locator("button[data-filter='flagged']").click()
            self.assertEqual(page.locator(".rail-item-btn").count(), 1)
            self.assertEqual(page.locator(".rail-item-btn").first.get_attribute("data-item"), "27-inch Monitor")
            page.locator("button[data-filter='decided']").click()
            self.assertEqual(page.locator(".rail-item-btn").count(), 3)

            # Report issues view + source inspector.
            page.locator("#btn-view-issues").click()
            self.assertIn("Missing tax", page.locator("#detail-pane").inner_text())
            page.locator("#detail-pane button:has-text('Inspect source')").first.click()
            self.assertIn("B.csv", page.locator("#inspector-body").inner_text())
            page.keyboard.press("Escape")

            # Export local JSON decision record and inspect downloaded file.
            with page.expect_download() as dl_info:
                page.locator("#btn-export-decisions").click()
            dl = dl_info.value
            self.assertEqual(dl.suggested_filename, "example_report_decisions.json")
            with tempfile.TemporaryDirectory() as tmpdir:
                out_path = Path(tmpdir) / dl.suggested_filename
                dl.save_as(str(out_path))
                exported = json.loads(out_path.read_text(encoding="utf-8"))

            self.assertEqual(exported["version"], 1)
            self.assertEqual(exported["record_type"], "quote_decision_record")
            self.assertEqual(exported["report_source"], "example_report.json")
            self.assertEqual(
                exported["summary"],
                {
                    "total_groups": 5,
                    "chosen_count": 2,
                    "deferred_count": 1,
                    "undecided_count": 2,
                    "discrepancy_flag_count": 1,
                    "report_issue_count": 2,
                },
            )
            by_item = {d["item"]: d for d in exported["decisions"]}
            self.assertEqual(by_item["USB-C Dock"]["calculated"], {"reason": "lowest", "winner": "2:3"})
            self.assertEqual(by_item["USB-C Dock"]["review"]["chosen_offer_id"], "3:2")
            self.assertIs(by_item["USB-C Dock"]["review"]["matches_calculated_winner"], False)
            self.assertEqual(by_item["USB-C Dock"]["review"]["reason"], "Supplier C guarantees 2-day local delivery")
            self.assertEqual(by_item["27-inch Monitor"]["calculated"], {"reason": "tie", "winner": None})
            self.assertEqual(by_item["27-inch Monitor"]["review"]["chosen_offer_id"], "2:4")
            self.assertEqual(
                by_item["27-inch Monitor"]["discrepancy_flags"],
                [
                    {
                        "scope": "offer",
                        "offer_id": "1:4",
                        "source": "A.csv",
                        "row": 4,
                        "note": "Confirm whether shipping includes liftgate fee",
                    }
                ],
            )
            self.assertEqual(by_item["HDMI Cable Pack"]["review"]["status"], "deferred")
            self.assertEqual(by_item["Keyboard"]["review"]["status"], "undecided")
            self.assertEqual(net, [])
            self.assertEqual(errs, [])
        finally:
            context.close()

    def test_hostile_strings_and_prototype_keys(self) -> None:
        context, page, net, errs = self._open()
        try:
            hostile = {
                "version": 1,
                "offers": [
                    {
                        "id": "1:2",
                        "supplier": "<img src=x onerror='window.__xss=1'>",
                        "item": "__proto__",
                        "quantity": 1,
                        "unit_price": "10.00",
                        "currency": "USD",
                        "shipping": "0.00",
                        "tax": "0.00",
                        "total": "10.00",
                        "source": "<img src=x onerror=window.__xss=9>.csv",
                        "row": 2,
                    },
                    {
                        "id": "2:2",
                        "supplier": "<script>window.__xss=2</script>",
                        "item": "constructor",
                        "quantity": 1,
                        "unit_price": "20.00",
                        "currency": "USD",
                        "shipping": "0.00",
                        "tax": "0.00",
                        "total": "20.00",
                        "source": "safe.csv",
                        "row": 2,
                    },
                ],
                "groups": [
                    {"item": "__proto__", "ids": ["1:2"], "winner": None, "reason": "single"},
                    {"item": "constructor", "ids": ["2:2"], "winner": None, "reason": "single"},
                ],
                "issues": [{"source": "safe.csv", "row": 3, "message": "<svg onload='window.__xss=3'>"}],
            }
            _upload_json(page, "hostile.json", hostile)
            self.assertTrue(page.locator("#workspace").is_visible())
            self.assertTrue(page.evaluate("() => window.__xss === undefined"))
            self.assertEqual(page.locator("img, svg").count(), 0)
            self.assertIn("<img src=x onerror='window.__xss=1'>", page.locator("#detail-pane").inner_text())

            page.locator("tr[data-offer-id='1:2'] button:has-text('Choose offer')").click()
            page.locator("#decision-reason-input").fill("<script>window.__xss=4</script>")
            page.locator("#flag-note-input").fill("<img src=x onerror='window.__xss=5'>")
            page.locator("#btn-add-flag").click()
            self.assertTrue(page.evaluate("() => window.__xss === undefined"))
            self.assertEqual(page.locator("img").count(), 0)
            self.assertEqual(net, [])
            self.assertEqual(errs, [])
        finally:
            context.close()

    def test_bad_file_validation_preserves_existing_state(self) -> None:
        offer_a = {
            "id": "1:2",
            "supplier": "A",
            "item": "K",
            "quantity": 1,
            "unit_price": "5.00",
            "currency": "USD",
            "shipping": "0.00",
            "tax": "0.00",
            "total": "5.00",
            "source": "A.csv",
            "row": 2,
        }
        offer_b = {**offer_a, "id": "2:2", "supplier": "B", "source": "B.csv"}
        cases = [
            ("invalid_json", "{not json", "Could not parse"),
            ("wrong_version", {"version": 2, "offers": [], "groups": [], "issues": []}, "version must be 1"),
            (
                "winner_on_tie",
                {
                    "version": 1,
                    "offers": [offer_a, offer_b],
                    "groups": [{"item": "K", "ids": ["1:2", "2:2"], "winner": "1:2", "reason": "tie"}],
                    "issues": [],
                },
                "winner must be null when reason is tie",
            ),
            (
                "null_winner_on_lowest",
                {
                    "version": 1,
                    "offers": [offer_a, offer_b],
                    "groups": [{"item": "K", "ids": ["1:2", "2:2"], "winner": None, "reason": "lowest"}],
                    "issues": [],
                },
                "winner must be an offer ID",
            ),
            (
                "windows_path_in_source",
                {
                    "version": 1,
                    "offers": [{**offer_a, "source": "C:\\quotes\\A.csv"}],
                    "groups": [{"item": "K", "ids": ["1:2"], "winner": None, "reason": "single"}],
                    "issues": [],
                },
                "file name only",
            ),
            (
                "traversal_in_issue_source",
                {
                    "version": 1,
                    "offers": [],
                    "groups": [],
                    "issues": [{"source": "../secret.csv", "row": 2, "message": "Bad"}],
                },
                "file name only",
            ),
            (
                "percentage_tax",
                {
                    "version": 1,
                    "offers": [{**offer_a, "tax": "8%"}],
                    "groups": [{"item": "K", "ids": ["1:2"], "winner": None, "reason": "single"}],
                    "issues": [],
                },
                "tax must be a non-negative decimal amount string",
            ),
            (
                "dangling_offer_id",
                {
                    "version": 1,
                    "offers": [],
                    "groups": [{"item": "K", "ids": ["1:2"], "winner": None, "reason": "single"}],
                    "issues": [],
                },
                "unknown offer ID",
            ),
        ]
        context, page, net, errs = self._open()
        try:
            page.locator("#btn-empty-example").click()
            self.assertIn("example_report.json", page.locator("#header-facts").inner_text())
            for label, payload, expected in cases:
                with self.subTest(case=label):
                    _upload_json(page, f"{label}.json", payload)
                    self.assertTrue(page.locator("#problem-banner").is_visible())
                    self.assertIn(expected, page.locator("#problem-banner").inner_text())
                    self.assertIn("example_report.json", page.locator("#header-facts").inner_text())
            self.assertEqual(net, [])
            self.assertEqual(errs, [])
        finally:
            context.close()

    def test_responsive_layouts_and_keyboard(self) -> None:
        for width, height, scheme in (
            (1280, 800, "light"),
            (1280, 800, "dark"),
            (390, 844, "light"),
            (390, 844, "dark"),
        ):
            with self.subTest(viewport=f"{width}x{height}", scheme=scheme):
                context, page, net, errs = self._open(width=width, height=height, color_scheme=scheme)
                try:
                    page.locator("#btn-empty-example").click()
                    self.assertEqual(page.locator(".btn-primary:visible").count(), 1)
                    overflow = page.evaluate(
                        "() => document.documentElement.scrollWidth > document.documentElement.clientWidth"
                    )
                    self.assertFalse(overflow, f"Horizontal overflow at {width}x{height} ({scheme})")

                    first_item = page.locator(".rail-item-btn").first
                    first_item.focus()
                    page.keyboard.press("ArrowDown")
                    focused = page.evaluate(
                        "() => document.activeElement && document.activeElement.getAttribute('data-item')"
                    )
                    self.assertEqual(focused, "27-inch Monitor")
                    page.keyboard.press("Enter")
                    self.assertIn("27-inch Monitor", page.locator("#detail-pane h2").inner_text())
                    self.assertEqual(net, [])
                    self.assertEqual(errs, [])
                finally:
                    context.close()


if __name__ == "__main__":
    unittest.main()
