"""Hovering an element to check that it shows no tooltip.

Counting the tooltips left after a hover can't show that none opened
(rtk_development#233): Quasar closes a tooltip when the page scrolls, and
a page that moves under the mouse ends the hover. So these checks record
every tooltip that opens, and fail when the element lost the hover.
"""

from __future__ import annotations

import time

from playwright.sync_api import Locator, expect

# How long an element must hold still before it's hovered, and how long
# that may take.
_STILL_MS = 1000
_SETTLE_LIMIT_S = 15
_HOVER_TRIES = 3
# Quasar shows a tooltip at once (no delay set): ample.
_WINDOW_MS = 1500

#: Record the tooltips that open (``window.__e2eTooltips``, their texts) and
#: the page's scrolls (``window.__e2eScrolls``, a count) from here on.
_RECORD_JS = """() => {
    window.__e2eTooltips = [];
    if (window.__e2eScrolls === undefined)
        window.addEventListener('scroll', () => window.__e2eScrolls++);
    window.__e2eScrolls = 0;
    window.__e2eTooltipObserver?.disconnect();
    window.__e2eTooltipObserver = new MutationObserver(records => {
        for (const node of records.flatMap(r => [...r.addedNodes])) {
            if (!(node instanceof Element)) continue;
            const tips = [...node.querySelectorAll('.q-tooltip')];
            if (node.matches('.q-tooltip')) tips.push(node);
            for (const tip of tips) window.__e2eTooltips.push(tip.textContent);
        }
    });
    window.__e2eTooltipObserver.observe(
        document.body, {childList: true, subtree: true});
}"""


def _is_hovered(element: Locator) -> bool:
    return bool(element.evaluate("e => e.matches(':hover')"))


def _wait_until_still(element: Locator) -> None:
    """Wait until *element* has kept its place on screen for a while."""
    element.scroll_into_view_if_needed()
    deadline = time.monotonic() + _SETTLE_LIMIT_S
    box, since = element.bounding_box(), time.monotonic()
    while (time.monotonic() - since) * 1000 < _STILL_MS:
        assert time.monotonic() < deadline, f"{element} never held still"
        element.page.wait_for_timeout(50)
        now = element.bounding_box()
        if now != box:
            box, since = now, time.monotonic()


def hover_when_still(element: Locator) -> None:
    """Hover *element* once the page has settled, recording tooltips and
    scrolls from just before the hover that counts."""
    for _ in range(_HOVER_TRIES):
        _wait_until_still(element)
        element.page.evaluate(_RECORD_JS)
        element.hover()
        if _is_hovered(element):
            break


def expect_tooltip_gone_while_hovered(element: Locator) -> None:
    """The tooltip open since :func:`hover_when_still` goes by itself: not
    because the page scrolled or *element* lost the hover."""
    page = element.page
    expect(page.locator(".q-tooltip")).to_have_count(0)
    assert page.evaluate("() => window.__e2eScrolls") == 0, (
        "the page scrolled, which closes any tooltip: nothing was checked"
    )
    assert _is_hovered(element), f"{element} lost the hover: nothing was checked"


def expect_no_tooltip_on_hover(element: Locator) -> None:
    """Hover *element* afresh: no tooltip opens, and none is showing."""
    page = element.page
    page.mouse.move(0, 0)
    hover_when_still(element)
    page.wait_for_timeout(_WINDOW_MS)

    opened = page.evaluate("() => window.__e2eTooltips")
    assert opened == [], f"tooltips opened on hover: {opened}"
    expect(page.locator(".q-tooltip")).to_have_count(0)
    assert _is_hovered(element), f"{element} lost the hover: nothing was checked"
