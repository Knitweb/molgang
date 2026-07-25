from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"

# every playable/observable 2D page ships headset support
PAGES = [
    "index.html",
    "lab-3d.html",
    "lab-analyze.html",
    "lab-immersive.html",
    "learn.html",
    "dashboard.html",
]


def test_quest_input_script_is_included_on_all_pages() -> None:
    for page in PAGES:
        assert 'src="quest-input.js"' in (WEB / page).read_text(), page


def test_quest_input_maps_controllers_and_cinema() -> None:
    js = (WEB / "quest-input.js").read_text()

    # cinema mode = fullscreen (the Quest Browser theater-screen trigger)
    assert "requestFullscreen" in js
    assert "cinema-btn" in js
    # controller → mouse: virtual cursor + click synthesis off the Gamepad API
    assert "getGamepads" in js
    assert "elementFromPoint" in js
    assert 'new MouseEvent("click"' in js
    # idempotent under double-include
    assert "window.MolgangQuestInput" in js


def test_lab3d_vr_controllers_are_wired() -> None:
    html = (WEB / "lab-3d.html").read_text()

    assert "XRControllerModelFactory" in html
    assert "getControllerGrip" in html
    assert "selectstart" in html          # trigger-grab rotate
    assert "inputSources" in html         # thumbstick spin/zoom + A-button
    assert "sessionstart" in html         # room-scale re-placement
    # VR placement survives re-renders: renderMolecule must not hardcode the pose
    assert "placeMolGroup" in html
    assert "molGroup.position.set(0, 0.2, 0)" in html  # only inside placeMolGroup
