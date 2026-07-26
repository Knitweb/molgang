"""molgang#255 follow-up — the classic render layer must escape peer-influenced data.

Player names, terms, cids and other peer-supplied strings replicate between
clients, so any interpolation into ``innerHTML`` without ``esc()`` is a stored
XSS surface (the CodeQL ``js/xss`` class fixed in #276). These tests pin that
discipline across all three copies of the client — web/, the serverless vendored
copy, and the PHP dapp — so a new render path can't quietly reintroduce a sink.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

APP_COPIES = [
    ROOT / "web" / "app.js",
    ROOT / "serverless" / "web" / "app.js",
    ROOT / "php" / "public" / "app.js",
]

# fields that carry peer-supplied or replicated strings; a bare `${x.<field>}`
# interpolation is exactly the pattern CodeQL flagged as js/xss.
PEER_FIELDS = (
    "name|by|term|title|topic|pid|cid|fiber_cid|fiber|label|ual|address|"
    "subject|object|relation|outcome|state_root"
)
RAW_SINK = re.compile(r"\$\{\s*[A-Za-z_$][\w$]*\.(?:%s)\s*\}" % PEER_FIELDS)

# known text-only sinks (never parsed as HTML): textContent assignments,
# showToast() (textContent), and vis.js node titles (plain-text tooltips).
# Keyed by distinctive line content so any NEW use of the raw pattern still
# fails the scan.
ALLOWED_TEXT_SINKS = (
    "bTitle.textContent = `L${n} ${st.title}`",   # level-up banner (textContent)
    'links · ${sp.by}`',                          # detectCaptures → showToast (textContent)
    'title: `${nd.address}\\n',                   # runSim → vis.DataSet tooltip (plain text)
)


def test_no_raw_peer_field_interpolations():
    for path in APP_COPIES:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if any(allowed in line for allowed in ALLOWED_TEXT_SINKS):
                continue
            hits = RAW_SINK.findall(line)
            assert not hits, (
                f"unescaped peer-field interpolation in {path.name}:{n}: {line.strip()}")


def test_esc_helper_defined_and_used_everywhere():
    for path in APP_COPIES:
        js = path.read_text(encoding="utf-8")
        assert re.search(r"const esc = ", js), f"esc() helper missing in {path}"
        assert js.count("esc(") >= 30, (
            f"{path} uses esc() only {js.count('esc(')}× — sanitation pass looks reverted")


def test_esc_replacement_table_neutralizes_html_metacharacters():
    for path in APP_COPIES:
        js = path.read_text(encoding="utf-8")
        for entity in ("&amp;", "&lt;", "&gt;", "&quot;"):
            assert entity in js, f"esc() replacement table in {path.name} lost {entity!r}"


def test_i18n_raw_key_fallback_never_reaches_innerhtml():
    """#276's i18n invariant: only strings straight from the locale JSONs may be
    injected as HTML; the attribute-derived raw-key fallback lands as text."""
    for path in (ROOT / "web" / "i18n.js", ROOT / "serverless" / "web" / "i18n.js"):
        js = path.read_text(encoding="utf-8")
        assert "el.innerHTML = resolved" in js, f"i18n html guard restructured in {path}"
        assert "const resolved = dict[key] ?? en[key]" in js, (
            f"resolved must come from the locale dicts only in {path}")
        assert "el.innerHTML = t(" not in js and "el.innerHTML = key" not in js
    # the vendored i18n copy is a byte-copy — keep it that way
    assert (ROOT / "web" / "i18n.js").read_bytes() == \
        (ROOT / "serverless" / "web" / "i18n.js").read_bytes(), (
        "serverless/web/i18n.js drifted from web/i18n.js — re-vendor")


def test_spiral_flash_selector_is_css_escaped():
    for name in ("web", "serverless/web"):
        js = (ROOT / name / "app.js").read_text(encoding="utf-8")
        assert 'data-cid="${CSS.escape(sp.cid)}"' in js, (
            f"{name}/app.js spiral flash selector lost CSS.escape")
