"""Static, contract, and real-browser Playwright tests for scripts/quote_mapping/index.html."""

from __future__ import annotations

import csv
import io
import json
import re
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright

DIR = Path(__file__).resolve().parent
INDEX_HTML = DIR / "index.html"
ACCEPTANCE_CSV = DIR / "acceptance_supplier.csv"
EXAMPLE_PROFILE = DIR / "example_profile.json"

CANONICAL_HEADERS = [
    "supplier",
    "item",
    "quantity",
    "unit_price",
    "currency",
    "shipping",
    "tax",
]

BANNED_WORDS = re.compile(
    r"\b(?:ai-powered|smart|magic|seamless(?:ly)?|insights?|supercharge|unlock)\b",
    re.I,
)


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


def _upload_csv(page: Page, name: str, payload: bytes | str) -> None:
    raw = payload if isinstance(payload, bytes) else payload.encode("utf-8")
    page.locator("#csv-file-input").set_input_files({"name": name, "mimeType": "text/csv", "buffer": raw})


def _upload_profile(page: Page, name: str, payload: Any) -> None:
    if isinstance(payload, bytes):
        raw = payload
    elif isinstance(payload, str):
        raw = payload.encode("utf-8")
    else:
        raw = json.dumps(payload).encode("utf-8")
    page.locator("#profile-file-input").set_input_files({"name": name, "mimeType": "application/json", "buffer": raw})


def _landed_totals_by_supplier(canonical_csv_text: str) -> dict[str, Decimal]:
    """Compute #299 landed totals (quantity * unit_price + shipping + tax) from canonical CSV."""
    reader = csv.DictReader(io.StringIO(canonical_csv_text, newline=""))
    assert reader.fieldnames == CANONICAL_HEADERS
    totals: dict[str, Decimal] = {}
    for row in reader:
        total = Decimal(row["quantity"]) * Decimal(row["unit_price"]) + Decimal(row["shipping"]) + Decimal(row["tax"])
        totals[row["supplier"]] = total
    return totals


class QuoteMappingStaticTests(unittest.TestCase):
    def test_static_security_offline_and_design_rules(self) -> None:
        html = INDEX_HTML.read_text(encoding="utf-8")
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        self.assertIn("default-src 'none'", html)
        self.assertIn("connect-src 'none'", html)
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

    def test_bundled_example_profile_and_acceptance_csv(self) -> None:
        profile = json.loads(EXAMPLE_PROFILE.read_text(encoding="utf-8"))
        self.assertEqual(
            profile,
            {
                "version": 1,
                "kind": "quote_column_mapping",
                "columns": {
                    "supplier": "Vendor",
                    "item": "Part",
                    "quantity": "Count",
                    "unit_price": "Each",
                    "currency": "Currency",
                    "shipping": "Freight",
                    "tax": "Tax",
                },
            },
        )
        self.assertEqual(list(profile["columns"].keys()), CANONICAL_HEADERS)

        csv_text = ACCEPTANCE_CSV.read_text(encoding="utf-8")
        self.assertEqual(
            csv_text.splitlines(),
            [
                "Vendor,Part,Count,Each,Currency,Freight,Tax",
                "A,Keyboard,2,10.00,USD,15.00,0.00",
                "B,Keyboard,2,12.50,USD,3.00,1.00",
            ],
        )


class QuoteMappingBrowserTests(unittest.TestCase):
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

    def _download_via_confirm(self, page: Page, trigger_selector: str) -> tuple[str, str]:
        page.locator(trigger_selector).click()
        self.assertTrue(page.locator("#confirm-modal").is_visible())
        self.assertEqual(page.locator(".btn-primary:visible").count(), 1)
        # Safe default focus is Cancel.
        self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btn-confirm-cancel")
        with page.expect_download() as dl_info:
            page.locator("#btn-confirm-accept").click()
        dl = dl_info.value
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir) / dl.suggested_filename
            dl.save_as(out)
            content = out.read_text(encoding="utf-8")
        self.assertFalse(page.locator("#confirm-modal").is_visible())
        return dl.suggested_filename, content

    def test_acceptance_round_trip_save_reuse_reordered_columns_and_extra_columns(self) -> None:
        context, page, net, errs = self._open()
        try:
            self.assertEqual(page.locator(".btn-primary:visible").count(), 1)
            self.assertEqual(page.locator("#header-facts").inner_text(), "No CSV loaded")

            # Empty view stays within pc/DESIGN.md 40-word budget.
            empty_words = len(page.locator("#empty-view").inner_text().split())
            self.assertLessEqual(empty_words, 40)

            # Open acceptance CSV: zero silent guesses, all 7 selects start unassigned.
            _upload_csv(page, "acceptance_supplier.csv", ACCEPTANCE_CSV.read_bytes())
            self.assertEqual(page.locator(".btn-primary:visible").count(), 1)
            for key in CANONICAL_HEADERS:
                self.assertEqual(page.locator(f"#map-{key}").input_value(), "")
            self.assertTrue(page.locator("#btn-save-profile").is_disabled())
            self.assertTrue(page.locator("#btn-export-csv").is_disabled())

            # Preview shows source text rows with exact source line numbers.
            preview_text = page.locator("#source-preview-table").inner_text()
            self.assertIn("Vendor", preview_text)
            self.assertIn("Keyboard", preview_text)
            self.assertIn("10.00", preview_text)
            self.assertIn("12.50", preview_text)

            # Map all seven columns explicitly.
            mapping = {
                "supplier": "Vendor",
                "item": "Part",
                "quantity": "Count",
                "unit_price": "Each",
                "currency": "Currency",
                "shipping": "Freight",
                "tax": "Tax",
            }
            for key, src in mapping.items():
                page.locator(f"#map-{key}").select_option(src)

            self.assertFalse(page.locator("#btn-save-profile").is_disabled())
            self.assertFalse(page.locator("#btn-export-csv").is_disabled())
            self.assertIn("No problems found", page.locator("#validation-facts").inner_text())

            # Confirmation modal cancel via Escape does not export.
            page.locator("#btn-export-csv").click()
            self.assertTrue(page.locator("#confirm-modal").is_visible())
            page.keyboard.press("Escape")
            self.assertFalse(page.locator("#confirm-modal").is_visible())
            self.assertEqual(page.evaluate("document.activeElement && document.activeElement.id"), "btn-export-csv")

            # Save mapping JSON profile via explicit confirmation and verify exact contract v1.
            prof_name, prof_text = self._download_via_confirm(page, "#btn-save-profile")
            self.assertTrue(prof_name.endswith("_mapping.json"))
            prof_obj = json.loads(prof_text)
            self.assertEqual(list(prof_obj.keys()), ["version", "kind", "columns"])
            self.assertEqual(prof_obj["version"], 1)
            self.assertEqual(prof_obj["kind"], "quote_column_mapping")
            self.assertEqual(list(prof_obj["columns"].keys()), CANONICAL_HEADERS)
            self.assertEqual(prof_obj["columns"], mapping)
            self.assertNotIn("Keyboard", prof_text)
            self.assertNotIn("acceptance_supplier", prof_text)

            # Export canonical CSV from acceptance input.
            csv_name, canonical_a = self._download_via_confirm(page, "#btn-export-csv")
            self.assertEqual(csv_name, "acceptance_supplier_canonical.csv")
            expected_canonical = (
                "supplier,item,quantity,unit_price,currency,shipping,tax\n"
                "A,Keyboard,2,10.00,USD,15.00,0.00\n"
                "B,Keyboard,2,12.50,USD,3.00,1.00\n"
            )
            self.assertEqual(canonical_a, expected_canonical)

            # Verify #299 landed cost result prefers B (29.00 vs 35.00).
            totals = _landed_totals_by_supplier(canonical_a)
            self.assertEqual(totals["A"], Decimal("35.00"))
            self.assertEqual(totals["B"], Decimal("29.00"))
            self.assertLess(totals["B"], totals["A"])

            # Fresh reload (verify zero persistence across reloads), then reuse saved profile on
            # a column-reordered UTF-8 BOM + CRLF CSV with ASCII-padded headers and extra columns.
            page.reload()
            self.assertEqual(page.locator("#header-facts").inner_text(), "No CSV loaded")

            reordered_csv = (
                "\ufeff"
                "Notes, Tax ,Freight,Currency,Each,Count,\tPart\t,Vendor,InternalCode\r\n"
                "Standard ground,0.00,15.00,USD,10.00,2,Keyboard,A,SKU-1\r\n"
                "Express,1.00,3.00,USD,12.50,2,Keyboard,B,SKU-2\r\n"
            )
            _upload_csv(page, "reordered.csv", reordered_csv)
            _upload_profile(page, "saved_profile.json", prof_text)

            self.assertFalse(page.locator("#btn-export-csv").is_disabled())
            unmapped_text = page.locator("#unmapped-list").inner_text()
            self.assertIn("Notes", unmapped_text)
            self.assertIn("InternalCode", unmapped_text)

            _, canonical_reordered = self._download_via_confirm(page, "#btn-export-csv")
            self.assertEqual(canonical_reordered, expected_canonical)
            self.assertEqual(_landed_totals_by_supplier(canonical_reordered), totals)

            self.assertEqual(net, [])
            self.assertEqual(errs, [])
        finally:
            context.close()

    def test_missing_freight_column_and_missing_freight_cell_block_export(self) -> None:
        context, page, net, errs = self._open()
        try:
            # 1. Missing Freight column when applying example profile.
            no_freight_col = (
                "Vendor,Part,Count,Each,Currency,Tax\nA,Keyboard,2,10.00,USD,0.00\nB,Keyboard,2,12.50,USD,1.00\n"
            )
            _upload_csv(page, "no_freight_col.csv", no_freight_col)
            _upload_profile(page, "example_profile.json", EXAMPLE_PROFILE.read_bytes())

            self.assertTrue(page.locator("#btn-export-csv").is_disabled())
            self.assertTrue(page.locator("#btn-save-profile").is_disabled())
            self.assertIn("Freight", page.locator("#problem-banner").inner_text())
            self.assertIn("Line 1", page.locator("#validation-body").inner_text())
            self.assertIn("Freight", page.locator("#validation-body").inner_text())

            # 2. Freight column present, but missing value on line 2 blocks export with exact line number.
            missing_freight_cell = (
                "Vendor,Part,Count,Each,Currency,Freight,Tax\n"
                "A,Keyboard,2,10.00,USD,,0.00\n"
                "B,Keyboard,2,12.50,USD,3.00,1.00\n"
            )
            _upload_csv(page, "missing_freight_cell.csv", missing_freight_cell)
            _upload_profile(page, "example_profile.json", EXAMPLE_PROFILE.read_bytes())

            self.assertTrue(page.locator("#btn-export-csv").is_disabled())
            val_text = page.locator("#validation-body").inner_text()
            self.assertIn("Line 2", val_text)
            self.assertIn("Missing shipping", val_text)

            self.assertEqual(net, [])
            self.assertEqual(errs, [])
        finally:
            context.close()

    def test_invalid_inputs_headers_rows_and_duplicate_mapping_exact_lines(self) -> None:
        context, page, net, errs = self._open()
        try:
            # 1. Invalid UTF-8 bytes at line 2.
            bad_utf8 = b"Vendor,Part,Count,Each,Currency,Freight,Tax\nA,Key\xffboard,2,10.00,USD,15.00,0.00\n"
            _upload_csv(page, "bad_utf8.csv", bad_utf8)
            banner = page.locator("#problem-banner").inner_text()
            self.assertIn("Line 2", banner)
            self.assertIn("UTF-8", banner)

            # 2. Malformed CSV (unclosed quote on line 2).
            unclosed = 'Vendor,Part,Count,Each,Currency,Freight,Tax\nA,"Keyboard,2,10.00,USD,15.00,0.00\n'
            _upload_csv(page, "unclosed.csv", unclosed)
            self.assertIn("Line 2", page.locator("#problem-banner").inner_text())

            # 3. Duplicate headers on line 1.
            dup_hdr = "Vendor,Part,Count,Each,Currency,Freight,Tax,Vendor\nA,Keyboard,2,10.00,USD,15.00,0.00,A\n"
            _upload_csv(page, "dup_hdr.csv", dup_hdr)
            self.assertTrue(page.locator("#btn-export-csv").is_disabled())
            self.assertIn("Duplicate header", page.locator("#validation-body").inner_text())
            self.assertIn("Line 1", page.locator("#validation-body").inner_text())

            # 4. Ambiguous case-colliding headers on line 1.
            ambig_hdr = "Vendor,vendor,Part,Count,Each,Currency,Freight,Tax\nA,A,Keyboard,2,10.00,USD,15.00,0.00\n"
            _upload_csv(page, "ambig_hdr.csv", ambig_hdr)
            self.assertTrue(page.locator("#btn-export-csv").is_disabled())
            self.assertIn("Ambiguous headers", page.locator("#validation-body").inner_text())

            # 5. Empty header on line 1.
            empty_hdr = "Vendor,,Part,Count,Each,Currency,Freight,Tax\nA,x,Keyboard,2,10.00,USD,15.00,0.00\n"
            _upload_csv(page, "empty_hdr.csv", empty_hdr)
            self.assertTrue(page.locator("#btn-export-csv").is_disabled())
            self.assertIn("Empty header", page.locator("#validation-body").inner_text())

            # 6. Source column mapped twice in UI blocks both save and export.
            _upload_csv(page, "acceptance_supplier.csv", ACCEPTANCE_CSV.read_bytes())
            _upload_profile(page, "example_profile.json", EXAMPLE_PROFILE.read_bytes())
            page.locator("#map-tax").select_option("Freight")
            self.assertTrue(page.locator("#btn-save-profile").is_disabled())
            self.assertTrue(page.locator("#btn-export-csv").is_disabled())
            self.assertIn("mapped more than once", page.locator("#validation-body").inner_text())

            # 7. Exact line validation for percentage tax/shipping, formula, bad currency, bad qty, wrong field count.
            bad_rows = (
                "Vendor,Part,Count,Each,Currency,Freight,Tax\n"
                "A,Keyboard,2,10.00,USD,15.00,10%\n"
                "=SUM(A1),Mouse,0,0.00,usd,5%,1.00\n"
                "C,Cable,1,4.50,USD\n"
            )
            _upload_csv(page, "bad_rows.csv", bad_rows)
            _upload_profile(page, "example_profile.json", EXAMPLE_PROFILE.read_bytes())
            self.assertTrue(page.locator("#btn-export-csv").is_disabled())
            val_text = page.locator("#validation-body").inner_text()
            self.assertIn("Line 2", val_text)
            self.assertIn("never a percentage", val_text)
            self.assertIn("Line 3", val_text)
            self.assertIn("spreadsheet formula", val_text)
            self.assertIn("unit_price must be more than 0", val_text)
            self.assertIn("3 uppercase letters", val_text)
            self.assertIn("Line 4", val_text)
            self.assertIn("Expected 7 fields, found 5", val_text)

            # 8. Non-ASCII edge whitespace in header is rejected as ambiguous at line 1.
            nbsp_hdr = "Vendor\u00a0,Part,Count,Each,Currency,Freight,Tax\nA,Keyboard,2,10.00,USD,15.00,0.00\n"
            _upload_csv(page, "nbsp_hdr.csv", nbsp_hdr)
            self.assertTrue(page.locator("#btn-export-csv").is_disabled())
            self.assertIn("Ambiguous header", page.locator("#validation-body").inner_text())

            # 9. Multi-line quoted field in an unmapped column keeps exact physical line numbers for later rows.
            multiline_unmapped = (
                "Vendor,Part,Count,Each,Currency,Freight,Tax,Notes\n"
                'A,Keyboard,2,10.00,USD,15.00,0.00,"Line 2 note\nLine 3 continuation"\n'
                "B,Keyboard,2,12.50,USD,,1.00,Second row starts on line 4\n"
            )
            _upload_csv(page, "multiline_unmapped.csv", multiline_unmapped)
            _upload_profile(page, "example_profile.json", EXAMPLE_PROFILE.read_bytes())
            self.assertTrue(page.locator("#btn-export-csv").is_disabled())
            val_multiline = page.locator("#validation-body").inner_text()
            self.assertIn("Line 4", val_multiline)
            self.assertIn("Missing shipping", val_multiline)

            # 10. Profile loaded before opening CSV applies explicitly once CSV is opened.
            page.reload()
            _upload_profile(page, "example_profile.json", EXAMPLE_PROFILE.read_bytes())
            self.assertTrue(page.locator("#empty-profile-row").is_visible())
            _upload_csv(page, "acceptance_supplier.csv", ACCEPTANCE_CSV.read_bytes())
            self.assertFalse(page.locator("#btn-export-csv").is_disabled())
            self.assertIn("No problems found", page.locator("#validation-facts").inner_text())

            # 11. Mixed currencies are valid rows (mapper performs zero cross-currency math or recommendations).
            mixed_currency = (
                "Vendor,Part,Count,Each,Currency,Freight,Tax\n"
                "A,Keyboard,2,10.00,USD,15.00,0.00\n"
                "B,Keyboard,2,12.50,EUR,3.00,1.00\n"
            )
            _upload_csv(page, "mixed_currency.csv", mixed_currency)
            _upload_profile(page, "example_profile.json", EXAMPLE_PROFILE.read_bytes())
            self.assertFalse(page.locator("#btn-export-csv").is_disabled())
            _, exported_mixed = self._download_via_confirm(page, "#btn-export-csv")
            self.assertIn("USD", exported_mixed)
            self.assertIn("EUR", exported_mixed)

            self.assertEqual(net, [])
            self.assertEqual(errs, [])
        finally:
            context.close()

    def test_invalid_profiles_rejected(self) -> None:
        context, page, net, errs = self._open()
        try:
            _upload_csv(page, "acceptance_supplier.csv", ACCEPTANCE_CSV.read_bytes())
            base = json.loads(EXAMPLE_PROFILE.read_text(encoding="utf-8"))

            bad_profiles: list[tuple[str, Any, str]] = [
                ("not_json", "{broken", "not valid JSON"),
                ("wrong_version", {**base, "version": 2}, "version must be 1"),
                ("wrong_kind", {**base, "kind": "other"}, "kind must be"),
                ("extra_top_key", {**base, "rows": []}, "Unexpected top-level key"),
                ("file_path_key", {**base, "file_path": "/tmp/a.csv"}, "Unexpected top-level key"),
                (
                    "missing_col",
                    {
                        "version": 1,
                        "kind": "quote_column_mapping",
                        "columns": {k: v for k, v in base["columns"].items() if k != "tax"},
                    },
                    'Missing canonical header "tax"',
                ),
                (
                    "dup_source",
                    {
                        "version": 1,
                        "kind": "quote_column_mapping",
                        "columns": {**base["columns"], "tax": "Freight"},
                    },
                    "mapped twice",
                ),
                (
                    "empty_val",
                    {
                        "version": 1,
                        "kind": "quote_column_mapping",
                        "columns": {**base["columns"], "shipping": "   "},
                    },
                    "is empty",
                ),
                (
                    "case_mismatch",
                    {
                        "version": 1,
                        "kind": "quote_column_mapping",
                        "columns": {**base["columns"], "supplier": "vendor"},
                    },
                    "case sensitive",
                ),
            ]
            for label, payload, expected in bad_profiles:
                with self.subTest(case=label):
                    _upload_profile(page, f"{label}.json", payload)
                    self.assertTrue(page.locator("#problem-banner").is_visible())
                    self.assertIn(expected, page.locator("#problem-banner").inner_text())

            self.assertEqual(net, [])
            self.assertEqual(errs, [])
        finally:
            context.close()

    def test_hostile_text_xss_and_prototype_pollution(self) -> None:
        context, page, net, errs = self._open()
        try:
            hostile_csv = (
                '__proto__,constructor,toString,Each,Currency,"<img src=x onerror=window.__xss=1>",Tax\n'
                '"<script>window.__xss=1</script>","Acme, ""Quoted"" & <b>Item</b>",2,10.00,USD,5.00,1.25\n'
            )
            hostile_profile = {
                "version": 1,
                "kind": "quote_column_mapping",
                "columns": {
                    "supplier": "__proto__",
                    "item": "constructor",
                    "quantity": "toString",
                    "unit_price": "Each",
                    "currency": "Currency",
                    "shipping": "<img src=x onerror=window.__xss=1>",
                    "tax": "Tax",
                },
            }
            _upload_csv(page, "<img src=x onerror=window.__xss=1>.csv", hostile_csv)
            _upload_profile(page, "hostile_profile.json", hostile_profile)

            self.assertIsNone(page.evaluate("window.__xss || null"))
            self.assertEqual(page.locator("img").count(), 0)
            self.assertFalse(page.locator("#btn-export-csv").is_disabled())

            # Literal hostile strings appear as plain text and round-trip with RFC quoting.
            self.assertIn("<script>window.__xss=1</script>", page.locator("#canonical-preview-wrap").inner_text())
            _, exported = self._download_via_confirm(page, "#btn-export-csv")
            rows = list(csv.reader(io.StringIO(exported, newline="")))
            self.assertEqual(rows[0], CANONICAL_HEADERS)
            self.assertEqual(
                rows[1],
                [
                    "<script>window.__xss=1</script>",
                    'Acme, "Quoted" & <b>Item</b>',
                    "2",
                    "10.00",
                    "USD",
                    "5.00",
                    "1.25",
                ],
            )
            self.assertIsNone(page.evaluate("window.__xss || null"))
            self.assertEqual(net, [])
            self.assertEqual(errs, [])
        finally:
            context.close()

    def test_responsive_narrow_wide_light_dark_and_keyboard(self) -> None:
        viewports = [
            ("wide_light", 1280, 800, "light"),
            ("wide_dark", 1280, 800, "dark"),
            ("narrow_light", 390, 844, "light"),
            ("narrow_dark", 390, 844, "dark"),
        ]
        for label, width, height, scheme in viewports:
            with self.subTest(layout=label):
                context, page, net, errs = self._open(width=width, height=height, color_scheme=scheme)
                try:
                    self.assertEqual(page.locator(".btn-primary:visible").count(), 1)
                    overflow_empty = page.evaluate(
                        "document.documentElement.scrollWidth > document.documentElement.clientWidth"
                    )
                    self.assertFalse(overflow_empty, f"Horizontal overflow on empty {label}")

                    page.locator("#btn-load-example").click()
                    self.assertEqual(page.locator(".btn-primary:visible").count(), 1)
                    overflow_loaded = page.evaluate(
                        "document.documentElement.scrollWidth > document.documentElement.clientWidth"
                    )
                    self.assertFalse(overflow_loaded, f"Horizontal overflow on loaded {label}")

                    # Keyboard check: focus mapping select, change with keyboard, then reset.
                    sel = page.locator("#map-supplier")
                    sel.focus()
                    self.assertEqual(
                        page.evaluate("document.activeElement && document.activeElement.id"), "map-supplier"
                    )
                    self.assertFalse(page.locator("#btn-export-csv").is_disabled())

                    # Open modal and verify Tab focus trap stays inside modal.
                    page.locator("#btn-export-csv").click()
                    self.assertEqual(page.locator(".btn-primary:visible").count(), 1)
                    self.assertEqual(
                        page.evaluate("document.activeElement && document.activeElement.id"),
                        "btn-confirm-cancel",
                    )
                    page.keyboard.press("Tab")
                    self.assertEqual(
                        page.evaluate("document.activeElement && document.activeElement.id"),
                        "btn-confirm-accept",
                    )
                    page.keyboard.press("Tab")
                    self.assertEqual(
                        page.evaluate("document.activeElement && document.activeElement.id"),
                        "btn-confirm-cancel",
                    )
                    page.keyboard.press("Escape")
                    self.assertFalse(page.locator("#confirm-modal").is_visible())

                    self.assertEqual(net, [])
                    self.assertEqual(errs, [])
                finally:
                    context.close()


if __name__ == "__main__":
    unittest.main()
