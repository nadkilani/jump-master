# Synthetic office panels with Tabler outline icons

[Tabler Icons 3.34.1](https://www.npmjs.com/package/@tabler/icons/v/3.34.1) is MIT licensed. The npm metadata integrity digest matched the downloaded package. The 33 outline icons used here come from that pinned archive. No icons are bundled in this repository. Keep the notice below with any reproduced artwork.

Fetch once in a scratch directory. No package installation or extraction is required.

```sh
export TABLER_ROOT=/workspace/scratch/iconbench/tabler
mkdir -p "$TABLER_ROOT"
(
  cd "$TABLER_ROOT"
  curl -fsSL https://registry.npmjs.org/@tabler/icons/-/icons-3.34.1.tgz -o icons-3.34.1.tgz
  echo '8a240158e3270b4eccbe6ce5c50c01f1d2aade54f67deea86b49362802c6c022  icons-3.34.1.tgz' | sha256sum -c -
)
```

Call `panels.install(page, Path(os.environ["TABLER_ROOT"]), family, seed)` on an isolated Playwright Chromium page with 900×580 CSS pixels, device scale factor 1, and networking disabled. The loader verifies the archive and reads only selected SVG members. The HTML blocks remote assets. Use `sheet` or `editor` for the family. The returned labels and CSS rectangles are for the independent grader only. Screen pixels alone should reach the locator.

Each seed places 10–16 distinct target icons and three distractors drawn from an eight-icon pool. Size varies per icon from 16 to 32 pixels in steps of four. All button targets are 38×38 pixels. Stroke opacity varies independently. Either dots orientation can represent the same “more” action. These synthetic panels use real open-source artwork and original mock content. They do not exercise a running desktop application. Only seeds 0–2 were used for preflight geometry checks.

## Upstream license from package/LICENSE

MIT License

Copyright (c) 2020-2024 Paweł Kuna

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
