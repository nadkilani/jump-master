# Writing and designing the Jump Master site

The site should read like a finished product from a company that cares about detail. The model is Apple's product pages: light, centred, one idea per section, large type, real pictures of the product, and short plain sentences.

## Look

- White and the app's own warm off-white (`#f5f5f0`) for sections, one black section for contrast, near-black text (`#1d1d1f`), grey secondary text, blue for links and the download button. The app's orange appears only in pictures of the app.
- The system font at large sizes with tight letter spacing. No monospace labels, no numbered cards, no pills or badges, no gradients, glass or glow.
- One headline, one short sentence under it, then a picture. Leave the space empty. Smaller things share a grid of tiles, two across, each with its own headline and picture.
- Pictures are real windows of the app with made-up people and files, taken at twice the size by the Windows test run (`pc/features/SitePictures.cs`) and kept as `docs/assets/site-*.png`. The Desks table on the home page is drawn in the page as an example.
- A picture may rise a little as it comes into view. Nothing waits for it to be read, and it stands still for people who ask for less motion.

## Words

- Say what it does in the words a person would use out loud. "Talk to your PC." "You stay in charge."
- The home page stays under 200 words, menus and footer included. A section is a headline, a picture and at most two short sentences. Detail goes in the user guide.
- What’s new is a list of sentences a person can say, each with what comes back. The comparison is one table with short cells and its sources.
- No hype words, no exclamation marks, no em dashes, no arrows in running text.
- A number goes in large type with a short caption, and its source goes in a numbered note at the foot of the page that links to `docs/benchmarks.md`. Name the version a score was measured on.
- State only what the app does today. Limits live in the user guide and the questions section, said once.

## Before publishing a release

1. Point every download and checksum link at the latest public release tag.
2. Copy the `site-*.png` pictures from the newest Windows run.
3. Open `docs/index.html` at desktop and phone widths. The film opens and both recordings play.
4. Keep `docs/llms.txt`, `README.md`, `docs/index.html` and the comparison page on the same version and the same numbers.
