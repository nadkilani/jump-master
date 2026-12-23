//! Websites that are never shared (`--exclude-site`, pc/features/HiddenSites.cs).
//!
//! While a browser window that would be shown has one of them open, the
//! session holds everything: no picture, no text of a window, no input. What
//! a browser shows is read from the browser itself, before and after each
//! picture: the address of its page, and its address bar. While a window says
//! neither, everything is held too. Everything here is
//! pure; `win/ax.rs` reads the windows.

/// Browsers, by program name. Another app that shows web pages is an app:
/// it can be hidden whole (`--exclude-app`).
const BROWSERS: [&str; 16] = [
    "chrome", "msedge", "firefox", "brave", "opera", "opera_gx", "vivaldi", "chromium", "arc", "zen", "librewolf", "waterfox",
    "floorp", "thorium", "comet", "iexplore",
];

pub fn is_browser(image_path: &str) -> bool {
    BROWSERS.iter().any(|b| crate::winlist::exe_matches(image_path, b))
}

/// The host of an address as a page (`https://www.chase.com/a`) or an
/// address bar (`chase.com/a`) gives it. None for what names no site: a
/// search, `about:blank`, a file, a page of the browser's own.
pub fn host(address: &str) -> Option<String> {
    let mut rest = address.trim();
    // "view-source:https://..." and "blob:https://..." show that site too.
    while let Some(inner) = ["view-source:", "blob:"].iter().find_map(|p| strip_prefix_ci(rest, p)) {
        rest = inner;
    }
    // A reader view shows the site named in it: "about:reader?url=https%3A...".
    let inner;
    if READERS.iter().any(|p| strip_prefix_ci(rest, p).is_some()) {
        inner = percent_decoded(rest.split_once("url=")?.1.split('&').next()?);
        if READERS.iter().any(|p| strip_prefix_ci(&inner, p).is_some()) {
            return None;
        }
        return host(&inner);
    }
    let scheme = rest.split_once("://");
    if let Some((scheme, after)) = scheme {
        if !["http", "https", "ws", "wss", "ftp"].iter().any(|s| s.eq_ignore_ascii_case(scheme)) {
            return None;
        }
        rest = after;
    }
    let authority = rest.split(['/', '\\', '?', '#']).next()?;
    let named = authority.rsplit('@').next()?;
    let named = match named.rsplit_once(':') {
        Some((name, port)) if port.bytes().all(|b| b.is_ascii_digit()) => name,
        Some(_) if scheme.is_none() && !named.starts_with('[') => return None, // "about:blank"
        _ => named,
    };
    let host = letters(&named.trim_end_matches('.').to_lowercase());
    let numbered = host.starts_with('[') && host.ends_with(']'); // [::1]
    let plain = !host.is_empty()
        && host.chars().all(|c| match c {
            '.' | '-' | '_' => true,
            '[' | ']' | ':' => numbered,
            // Marks and emoji can be in a name too.
            c => !(c.is_ascii_punctuation() || c.is_whitespace() || c.is_control()),
        });
    (plain && (scheme.is_some() || numbered || host.contains('.') || host == "localhost")).then_some(host)
}

const READERS: [&str; 2] = ["about:reader", "read:"];

fn percent_decoded(text: &str) -> String {
    let b = text.as_bytes();
    let (mut out, mut i) = (Vec::new(), 0);
    while i < b.len() {
        let hex = |at: usize| b.get(at).and_then(|c| (*c as char).to_digit(16));
        match (b[i], hex(i + 1), hex(i + 2)) {
            (b'%', Some(hi), Some(lo)) => {
                out.push((hi * 16 + lo) as u8);
                i += 3;
            }
            (c, ..) => {
                out.push(c);
                i += 1;
            }
        }
    }
    String::from_utf8_lossy(&out).into_owned()
}

/// A host in the letters people write: a page's address has "bücher.example"
/// as "xn--bcher-kva.example". A part that does not decode stays as it is.
fn letters(host: &str) -> String {
    let part = |p: &str| p.strip_prefix("xn--").and_then(punycode).unwrap_or_else(|| p.to_string());
    host.split('.').map(part).collect::<Vec<_>>().join(".")
}

/// Punycode as in RFC 3492, section 6.2.
fn punycode(text: &str) -> Option<String> {
    let (plain, coded) = text.rsplit_once('-').unwrap_or(("", text));
    let mut out: Vec<char> = plain.chars().collect();
    let (mut n, mut i, mut bias) = (128u32, 0u32, 72u32);
    let mut digits = coded.bytes().peekable();
    while digits.peek().is_some() {
        let (before, mut weight, mut k) = (i, 1u32, 36u32);
        loop {
            let digit = match digits.next()? {
                c @ b'a'..=b'z' => c - b'a',
                c @ b'0'..=b'9' => c - b'0' + 26,
                _ => return None,
            } as u32;
            i = i.checked_add(digit.checked_mul(weight)?)?;
            let t = k.saturating_sub(bias).clamp(1, 26);
            if digit < t {
                break;
            }
            weight = weight.checked_mul(36 - t)?;
            k += 36;
        }
        let len = out.len() as u32 + 1;
        let mut delta = (i - before) / if before == 0 { 700 } else { 2 };
        delta += delta / len;
        k = 0;
        while delta > 455 {
            delta /= 35;
            k += 36;
        }
        bias = k + 36 * delta / (delta + 38);
        n = n.checked_add(i / len)?;
        i %= len;
        out.insert(i as usize, char::from_u32(n)?);
        i += 1;
    }
    Some(out.into_iter().collect())
}

fn strip_prefix_ci<'a>(text: &'a str, prefix: &str) -> Option<&'a str> {
    let head = text.get(..prefix.len())?;
    head.eq_ignore_ascii_case(prefix).then(|| &text[prefix.len()..])
}

/// The listed site that `address` belongs to: itself or a part of it
/// (`secure.chase.com` of `chase.com`, never `notchase.com`).
pub fn listed<'a>(address: &str, sites: &'a [String]) -> Option<&'a str> {
    let host = host(address)?;
    sites
        .iter()
        .find(|s| host.strip_suffix(letters(s).as_str()).is_some_and(|sub| sub.is_empty() || sub.ends_with('.')))
        .map(String::as_str)
}

/// What one window of a browser says about its page.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Shown {
    /// The address of each page in it: the tab, a side bar, developer tools.
    pub pages: Vec<String>,
    /// Its address bar, when it has one and it could be read. While the
    /// person types in it, its words are not where the page is from.
    pub bar: Option<String>,
    pub typing: bool,
    /// A browser's own window with a page, not a menu, a tip or a file dialog.
    pub main: bool,
    /// Not all of it could be read: it may have a page this does not name.
    pub partial: bool,
}

/// A page of the browser's own (`chrome://newtab`, `about:blank`). A side bar
/// can be one too, so alone it does not say what the window shows.
fn own_page(address: &str) -> bool {
    const OWN: [&str; 15] = [
        "chrome", "edge", "brave", "opera", "vivaldi", "browser", "arc", "comet", "chrome-untrusted", "chrome-search", "chrome-error",
        "chrome-extension", "extension", "moz-extension", "devtools",
    ];
    let a = address.trim();
    let about = strip_prefix_ci(a, "about:").is_some() && strip_prefix_ci(a, READERS[0]).is_none();
    about || a.split_once("://").is_some_and(|(s, _)| OWN.iter().any(|k| k.eq_ignore_ascii_case(s)))
}

/// Does it say what is open? An address of a kind not known here does not.
fn says(address: &str) -> bool {
    own_page(address) || strip_prefix_ci(address.trim(), "file:").is_some() || host(address).is_some()
}

impl Shown {
    fn known(&self) -> bool {
        let silent = self.pages.iter().filter(|p| !says(p)).count();
        // No page at all: the browser has not built its tree yet, and the
        // address bar names one half of two tabs side by side.
        if self.partial || self.pages.is_empty() || (silent > 0 && self.pages.len() > 1) {
            return false;
        }
        match &self.bar {
            // Words that name no site (typed and left there) say nothing.
            Some(b) if !self.typing && (b.trim().is_empty() || says(b)) => true,
            Some(_) => silent == 0,
            None => self.pages.iter().any(|p| says(p) && !own_page(p)),
        }
    }
}

/// Why nothing may be shown now, or None. `windows` are the windows of one
/// browser that would be shown.
pub fn held(windows: &[Shown], sites: &[String]) -> Option<String> {
    let site = windows.iter().find_map(|w| {
        let bar = w.bar.as_deref().filter(|_| !w.typing);
        w.pages.iter().map(String::as_str).chain(bar).find_map(|a| listed(a, sites))
    });
    if let Some(site) = site {
        return Some(format!("frame held: {site} is on your list of websites that are never shared"));
    }
    windows.iter().any(|w| w.main && !w.known()).then(|| HOLD_UNKNOWN_SITE.to_string())
}

pub const HOLD_UNKNOWN_SITE: &str =
    "frame held: a browser does not say which website it has open, and some are on your list of websites that are never shared";

/// The parts of one window looked at, and how far down, before giving up.
/// A browser's own window has about a hundred.
pub const MOST_PARTS: usize = 600;
pub const MOST_DEPTH: usize = 16;

/// The address bar, by the name its browser gives the field: Chromium's
/// (Chrome, Edge, Brave, Opera, Vivaldi) and Firefox's.
pub fn is_address_bar(class: &str, automation_id: &str) -> bool {
    class == "OmniboxViewViews" || automation_id == "urlbar-input"
}

/// The class of a browser's own windows: Chromium's, Firefox's and Internet
/// Explorer's. Its file dialogs have others. Chromium's menus, tips and
/// drop-downs have this one too: those belong to a window (`win/ax.rs`).
pub fn is_browser_window(class: &str) -> bool {
    class.starts_with("Chrome_WidgetWin_") || class == FIREFOX_WINDOW || class == "IEFrame"
}
pub const FIREFOX_WINDOW: &str = "MozillaWindowClass";

/// Whether the address bar or a page can be inside a control of this kind.
/// A tab strip, a list of bookmarks or a menu can be long and has neither.
pub fn may_hold_a_page(control_type: i32) -> bool {
    use crate::uia::control::*;
    const TAB: i32 = 50018;
    const LIST: i32 = 50008;
    const TREE: i32 = 50023;
    ![
        BUTTON, SPLIT_BUTTON, CHECK_BOX, EDIT, HYPERLINK, IMAGE, LIST_ITEM, MENU, MENU_ITEM, RADIO_BUTTON, SLIDER, SPINNER, TAB_ITEM,
        TEXT, TREE_ITEM, DATA_ITEM, HEADER, TAB, LIST, TREE,
    ]
    .contains(&control_type)
}

/// Is `lower` hidden whole behind one of the windows above it?
pub fn covered(lower: [f64; 4], above: &[[f64; 4]]) -> bool {
    above.iter().any(|a| {
        a[0] <= lower[0] && a[1] <= lower[1] && a[0] + a[2] >= lower[0] + lower[2] && a[1] + a[3] >= lower[1] + lower[3]
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn list(names: &[&str]) -> Vec<String> {
        names.iter().map(|n| n.to_string()).collect()
    }

    #[test]
    fn the_host_of_an_address() {
        for (address, want) in [
            ("https://www.chase.com/personal?x=1", "www.chase.com"),
            ("chase.com", "chase.com"),
            ("CHASE.com./a", "chase.com"),
            ("https://user:pw@secure.chase.com:8443/x", "secure.chase.com"),
            ("https://evil.example/https://chase.com", "evil.example"),
            ("https://chase.com@evil.example/", "evil.example"),
            ("view-source:https://chase.com/", "chase.com"),
            ("http://localhost:3000/", "localhost"),
            ("localhost:3000", "localhost"),
            ("127.0.0.1:5000/a", "127.0.0.1"),
            ("https://intranet/", "intranet"),
            ("bücher.example/a", "bücher.example"),
            ("https://xn--bcher-kva.example/", "bücher.example"),
            ("https://xn--fiqs8s/", "中国"),
            ("https://www.xn--mnchen-3ya.xn--p1ai", "www.münchen.рф"),
            ("https://xn--0.example/", "xn--0.example"),
            ("https://xn--j2bd4cyac6f.example/", "हिन्दि.example"),
            ("https://i❤.ws/", "i❤.ws"),
            ("http://[::1]:3000/a", "[::1]"),
            ("[::1]:3000", "[::1]"),
            ("about:reader?url=https%3A%2F%2Fwww.chase.com%2Fa&x=1", "www.chase.com"),
            ("read://https_www.chase.com/?url=https%3A%2F%2Fwww.chase.com%2Fa", "www.chase.com"),
        ] {
            assert_eq!(host(address).as_deref(), Some(want), "{address}");
        }
        for none in ["about:reader", "read://x/?url=read:a%3Furl=b", "", "hotels in lisbon", "about:blank", "chrome://settings", "edge://newtab/", "file:///C:/a.html", "weather", "é"] {
            assert_eq!(host(none), None, "{none}");
        }
    }

    #[test]
    fn a_site_and_its_parts_are_listed_and_a_look_alike_is_not() {
        let sites = list(&["chase.com", "mail.example"]);
        for yes in ["https://chase.com/", "secure.chase.com/login", "https://mail.example"] {
            assert!(listed(yes, &sites).is_some(), "{yes}");
        }
        assert!(listed("https://xn--bcher-kva.example/", &list(&["bücher.example"])).is_some());
        assert!(listed("bücher.example", &list(&["xn--bcher-kva.example"])).is_some());
        for no in ["https://notchase.com", "chase.com.evil.example", "https://example/", "chase", "search chase.com now"] {
            assert_eq!(listed(no, &sites), None, "{no}");
        }
    }

    #[test]
    fn a_window_holds_when_it_shows_a_listed_site_or_does_not_say() {
        let sites = list(&["chase.com"]);
        let shown = |pages: &[&str], bar: Option<&str>, typing| Shown { pages: list(pages), bar: bar.map(String::from), typing, main: true, partial: false };
        let fine = shown(&["https://a.example/"], Some("a.example"), false);
        let menu = Shown::default();
        for free in [
            fine.clone(),
            shown(&[""], Some("a.example/b"), false),
            shown(&["https://a.example/", "chrome-extension://abc/panel.html"], Some("a.example"), false),
            shown(&["file:///C:/a.pdf"], None, false),
            shown(&["https://a.example/"], None, false),          // full screen: no address bar
            shown(&["https://a.example/"], Some("chase.com"), true), // typing its name is not showing it
            shown(&["chrome://newtab/"], Some("wea"), true),
            shown(&["chrome://newtab/"], Some(""), false),
            shown(&["chrome-error://chromewebdata/"], Some("wronk.example"), true),
            shown(&["https://a.example/?q=x"], Some("chase bank hours"), false),
        ] {
            assert_eq!(held(&[menu.clone(), free.clone()], &sites), None, "{free:?}");
        }
        for listed in [
            shown(&["https://chase.com/"], Some("wea"), true),
            shown(&["https://a.example/"], Some("chase.com/x"), false), // the page is on its way
            shown(&["edge://sidebar", "https://www.chase.com/"], None, false),
            shown(&["about:reader?url=https%3A%2F%2Fchase.com%2F"], None, false),
            Shown { partial: true, ..shown(&["https://chase.com/"], None, false) },
        ] {
            let why = held(&[fine.clone(), listed.clone()], &sites);
            assert!(why.as_deref().is_some_and(|w| w.contains("chase.com is on your list")), "{listed:?} {why:?}");
        }
        for silent in [
            shown(&[], None, false),
            shown(&[], Some("a.example/b"), false),                    // its tree is not built yet
            shown(&["https://a.example/", ""], Some("a.example"), false), // two tabs side by side, one says nothing
            shown(&["edge://sidebar", ""], Some("wea"), true),
            shown(&["odd://a.example/"], None, false),
            Shown { partial: true, ..fine.clone() },
            shown(&[""], Some("a"), true),
            shown(&[], Some("chase bank hours"), false),
            shown(&["edge://sidebar"], None, false),
        ] {
            // Another window that does say does not speak for this one.
            assert_eq!(held(&[fine.clone(), silent.clone()], &sites).as_deref(), Some(HOLD_UNKNOWN_SITE), "{silent:?}");
        }
        assert_eq!(held(&[], &sites), None);
        assert_eq!(held(&[menu], &sites), None);
        // The brain and the app get at most 200 characters of it.
        assert!(HOLD_UNKNOWN_SITE.len() <= 200);
    }

    #[test]
    fn a_window_behind_a_larger_one_is_covered() {
        let w = [10.0, 10.0, 100.0, 100.0];
        assert!(covered(w, &[[0.0, 0.0, 200.0, 200.0]]) && covered(w, &[w]));
        assert!(!covered(w, &[]) && !covered(w, &[[20.0, 0.0, 200.0, 200.0]]));
    }

    #[test]
    fn a_browsers_own_windows() {
        assert!(["Chrome_WidgetWin_1", "MozillaWindowClass", "IEFrame"].iter().all(|c| is_browser_window(c)));
        assert!(!["#32770", "MozillaDropShadowWindowClass", ""].iter().any(|c| is_browser_window(c)));
    }

    #[test]
    fn browsers_by_program_name() {
        assert!(is_browser(r"C:\Program Files\Google\Chrome\Application\chrome.exe") && is_browser("msedge.exe"));
        assert!(!is_browser(r"C:\Windows\notepad.exe") && !is_browser("msedgewebview2.exe"));
    }
}
