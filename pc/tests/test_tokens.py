"""Colours, fonts, font sizes, spacing, radii and shadows are written only in
pc/Theme.cs (tokens) and used through pc/Ui.cs (the kit). This check fails on a
literal anywhere else in pc/**/*.cs, pc/Main.xaml or pc/Practice.xaml.

What could not move yet is listed in token_allowlist.txt as `path rule count`.
Counts only go down: a file over its count fails, and so does one under it
(lower the count in the same change)."""
from pathlib import Path
import re

PC = Path(__file__).resolve().parents[1]
ALLOWLIST = Path(__file__).with_name("token_allowlist.txt")
EXEMPT = {"Theme.cs", "Ui.cs"}

RULES = {
    # "#1A2B3C" and friends, in C# strings and XAML attributes.
    "hex-colour": re.compile(r"""["']#(?:[0-9A-Fa-f]{3,4}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})["']"""),
    # Brushes.White, Colors.Black, Color.FromArgb(...): Transparent is not a colour choice.
    "named-colour": re.compile(r"\b(?:Brushes|Colors)\.(?!Transparent\b)[A-Z]\w*|\bColor\.From(?:Argb|Rgb|ScRgb)\("),
    # XAML: Background="White" (anything but a resource or Transparent).
    "xaml-colour": re.compile(r'\b(?:Background|Foreground|Fill|Stroke|BorderBrush|CaretBrush)="(?!\{)(?!Transparent")[^"]*"'),
    # FontSize=15, FontSize="15", FontSize=symbol?15:13
    "font-size": re.compile(r"""FontSize\s*=\s*[^;,}\n)]*?(?<![\w.#])\d"""),
    "font-family": re.compile(r"""new\s+FontFamily\(|FontFamily="(?!\{)"""),
    "thickness": re.compile(r"new\s+Thickness\(\s*[-\d.]"),
    "corner-radius": re.compile(r"""CornerRadius\(\s*[-\d.]|CornerRadius="\s*\d"""),
    # XAML: Margin="8,0,0,0" (a token: Margin="{DynamicResource HeaderGap}").
    "xaml-spacing": re.compile(r'\b(?:Margin|Padding|BorderThickness)="(?!\{)[^"]*"'),
    "shadow": re.compile(r"new\s+(?:System\.Windows\.Media\.Effects\.)?(?:DropShadowEffect|BlurEffect)\b"),
}


def sources():
    files = [p for p in PC.rglob("*.cs") if "check" not in p.relative_to(PC).parts[:1] and p.name not in EXEMPT]
    return sorted(files + [PC / "Main.xaml", PC / "Practice.xaml"])


def counts():
    found = {}
    for path in sources():
        text = path.read_text(encoding="utf-8")
        for rule, pattern in RULES.items():
            n = len(pattern.findall(text))
            if n:
                found[(path.relative_to(PC).as_posix(), rule)] = n
    return found


def allowed():
    out = {}
    for line in ALLOWLIST.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            path, rule, n = line.split()
            assert rule in RULES, f"unknown rule in {ALLOWLIST.name}: {rule}"
            out[(path, rule)] = int(n)
    return out


def test_literals_only_in_the_theme():
    found, allow = counts(), allowed()
    over = {k: (n, allow.get(k, 0)) for k, n in found.items() if n > allow.get(k, 0)}
    under = {k: (found.get(k, 0), n) for k, n in allow.items() if found.get(k, 0) < n}
    assert not over, ("Use a token from pc/Theme.cs or a builder from pc/Ui.cs instead of these literals "
                      "(file, rule: found, allowed): " + repr(over))
    assert not under, f"Fewer literals than {ALLOWLIST.name} allows: lower these counts (found, allowed): {under!r}"


def test_the_rules_catch_literals():
    samples = {
        "hex-colour": 'Ink("#1A2B3C")', "named-colour": "Brushes.White", "xaml-colour": 'Fill="White"',
        "font-size": "FontSize=symbol?15:13", "font-family": 'new FontFamily("Segoe UI")',
        "thickness": "new Thickness(1,2,3,4)", "xaml-spacing": 'Margin="8,0,0,0"', "corner-radius": 'CornerRadius="9"',
        "shadow": "new DropShadowEffect{",
    }
    for rule, text in samples.items():
        assert RULES[rule].search(text), rule
    for clean in ("FontSize=Theme.SizeBody", 'FontSize="{DynamicResource SizeBody}"', "Brushes.Transparent",
                  'Background="{DynamicResource Paper}"', 'Margin="{DynamicResource HeaderGap}"', "new Thickness(Theme.S2)",
                  'Text="&#xE70D;"'):
        assert not any(p.search(clean) for p in RULES.values()), clean


# ---- contrast: every text colour on the background it is drawn on, read from Theme.cs

THEME = PC / "Theme.cs"
LOOKS = {"A": ["LookA"], "B": ["LookA", "LookB"], "C": ["LookA", "LookC"]}  # C's Signal is the accent fallback


def tables():
    text = THEME.read_text(encoding="utf-8")
    out = {}
    for name, body in re.findall(r"static readonly string\[,\] (\w+)=\{(.*?)\};", text, re.S):
        out[name] = re.findall(r'\{"(\w+)",\s*"(#?\w+)"(?:,\s*"(#\w+)")?\}', body)
    return out


def palettes():
    t = tables()
    for look, layers in LOOKS.items():
        for column, palette in ((1, "dark"), (2, "light")):
            p = {}
            for layer in layers:
                p.update({row[0]: row[column] for row in t[layer]})
            yield look, palette, p


def luminance(hex_colour):
    h = hex_colour.lstrip("#")
    def channel(v):
        s = int(v, 16) / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(h[i:i + 2]) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def test_every_palette_fills_every_token():
    tokens = [row[0] for row in tables()["LookA"]]
    # Edge (added 19 December 2026): the border of a field or menu, at 3 to 1 where Line is decoration.
    assert tokens == ["Ground", "Raised", "Line", "Edge", "Ink", "InkSoft", "InkFaint", "Signal", "OnSignal"]
    for look, palette, p in palettes():
        assert set(p) == set(tokens), (look, palette)
        assert all(re.fullmatch(r"#[0-9A-Fa-f]{6}", v) for v in p.values()), (look, palette, p)


def test_text_contrast_is_at_least_4_5_to_1_in_every_palette_and_look():
    pairs = [(fg, bg) for fg, bg, _ in tables()["TextOn"]]
    assert ("Ink", "Ground") in pairs and ("OnSignal", "Signal") in pairs and ("InkFaint", "Raised") in pairs
    low = []
    for look, palette, p in palettes():
        for fg, bg in pairs:
            ratio = contrast(p[fg], p[bg])
            if ratio < 4.5:
                low.append(f"{look} {palette}: {fg} on {bg} is {ratio:.2f} to 1")
    assert not low, low


def test_field_edges_are_at_least_3_to_1_in_every_palette_and_look():
    """WCAG 1.4.11: a field's or menu's border reads against the page and against its own fill."""
    pairs = [(fg, bg) for fg, bg, _ in tables()["EdgeOn"]]
    assert pairs == [("Edge", "Ground"), ("Edge", "Raised")]
    low = []
    for look, palette, p in palettes():
        for fg, bg in pairs:
            ratio = contrast(p[fg], p[bg])
            if ratio < 3:
                low.append(f"{look} {palette}: {fg} on {bg} is {ratio:.2f} to 1")
    assert not low, low


def test_fields_and_menus_use_the_edge_and_rules_stay_weak():
    xaml = (PC / "Main.xaml").read_text(encoding="utf-8")
    styles = {kind: re.search(rf'<Style TargetType="{kind}">(.*?)</Style>', xaml, re.S).group(1)
              for kind in ("TextBox", "PasswordBox", "ComboBox")}
    for kind, body in styles.items():
        assert "{DynamicResource Edge}" in body and "BorderBrush\" Value=\"{DynamicResource Line}" not in body, kind
    for name in ("TaskField", "KeyBlock"):
        block = xaml[xaml.index(f'Name="{name}"'):]
        block = block[:block.index("</Border.Style>")]
        assert 'Property="BorderBrush" Value="{DynamicResource Edge}"' in block, name
    assert 'BorderThickness="{DynamicResource RuleAbove}" BorderBrush="{DynamicResource Line}"' in xaml  # the footer rule


def test_the_signal_is_the_only_colour():
    """Neutrals plus one signal: every token but Signal is close to grey (B's warm paper included)."""
    for look, palette, p in palettes():
        for token, value in p.items():
            if token == "Signal":
                continue
            r, g, b = (int(value[i:i + 2], 16) for i in (1, 3, 5))
            assert max(r, g, b) - min(r, g, b) <= 32, (look, palette, token, value)
