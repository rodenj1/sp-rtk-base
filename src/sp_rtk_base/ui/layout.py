"""Shared page layout with navigation for SP-Base UI.

Provides a consistent header, left drawer navigation, and content area
across all pages. Optimized for mobile/tablet with responsive behavior.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from nicegui import ui

from sp_rtk_base import __version__ as app_version
from sp_rtk_base.services import (
    get_config_service,
    get_portal_events,
    get_update_check_service,
    get_update_service,
)
from sp_rtk_base.ui.portal_status import remote_session_banner
from sp_rtk_base.ui.update_progress import KIND_COLOURS, Banner, banner
from sp_rtk_base.ui.update_status import badge_text
from sp_rtk_base.update.state import UpdateStatus

_UPDATE_POLL_S = 1.0
"""How often the header badge and the page-wide banner look for a new check
result or Update status (an in-memory read and a ``stat`` of ``status.json``,
which is parsed again only when it changed)."""

_REMOTE_SESSION_POLL_S = 1.0
"""How often the "Remote session active" banner looks at the live Remote
sessions (in memory; :class:`PortalEvents` reads the agent every 2 s), so
it shows and clears within a few seconds."""

# Navigation structure: list of (section_header | None, label, path, icon)
# A None section_header means "no header before this item".
NAVIGATION_SECTIONS: list[tuple[str | None, list[tuple[str, str, str]]]] = [
    (
        None,
        [
            ("Dashboard", "/", "dashboard"),
        ],
    ),
    (
        "Configuration",
        [
            ("Input", "/input", "input"),
            ("Outputs", "/outputs", "output"),
        ],
    ),
    (
        "Survey",
        [
            ("Survey-In", "/survey", "explore"),
        ],
    ),
    (
        "System",
        [
            ("Network", "/network", "wifi"),
            ("Settings", "/settings", "settings"),
            ("Portal", "/portal", "cloud"),
            ("Advanced GPS", "/gps-config", "memory"),
        ],
    ),
]
"""Navigation menu sections with grouped items."""


@contextmanager
def page_layout(title: str) -> Generator[None, None, None]:
    """Context manager that wraps page content with the shared layout.

    Provides a responsive header with navigation drawer toggle,
    a left drawer with navigation links (overlay on mobile, push on desktop),
    and yields for page content.

    Args:
        title: The page title shown in the header.
    """
    ui.dark_mode(True)

    # Add viewport meta for mobile
    ui.add_head_html(
        '<meta name="viewport" content="width=device-width, initial-scale=1, '
        'maximum-scale=1, user-scalable=no">'
    )

    # Responsive CSS overrides
    ui.add_head_html("""
    <style>
    /* Touch-friendly: min 44px tap targets */
    .q-btn { min-height: 44px; min-width: 44px; }
    .q-field { min-height: 48px; }

    /* Mobile: stack cards vertically, full width */
    @media (max-width: 768px) {
        .sp-metric-row { flex-direction: column !important; }
        .sp-metric-row > * { width: 100% !important; flex: none !important; }
        .text-h4 { font-size: 1.5rem !important; }
        .q-dialog__inner > .q-card { width: 95vw !important; max-width: 95vw !important; }
    }

    /* Tablet: 2 columns */
    @media (min-width: 769px) and (max-width: 1024px) {
        .sp-metric-row { flex-wrap: wrap !important; }
        .sp-metric-row > * { flex: 1 1 45% !important; }
    }
    </style>
    """)

    with (
        ui.header(elevated=True)
        .classes("items-center justify-between q-px-md")
        .style("background-color: #1a1a2e")
    ):
        ui.button(on_click=lambda: left_drawer.toggle(), icon="menu").props(
            "flat color=white round"
        )
        ui.label("SP-Base").classes("text-h6 text-white q-ml-sm")
        _update_badge()
        ui.space()
        ui.label(title).classes("text-subtitle1 text-white")

    with (
        ui.left_drawer(
            top_corner=True,
            bottom_corner=True,
            value=False,  # Closed by default (mobile-first)
            elevated=True,
        )
        .classes("q-pa-md")
        .style("background-color: #16213e")
        .props("breakpoint=1024 behavior=mobile overlay") as left_drawer
    ):
        is_appliance = get_config_service().get_config().deployment.mode == "appliance"
        for section_header, items in NAVIGATION_SECTIONS:
            visible_items = [
                item for item in items if is_appliance or item[1] != "/network"
            ]
            if not visible_items:
                continue
            if section_header is not None:
                ui.separator().classes("q-my-sm")
                ui.label(section_header).classes(
                    "text-overline text-grey-6 q-mb-xs q-ml-sm"
                )
            for label, path, icon in visible_items:
                _nav_link(label, path, icon, left_drawer)

    with ui.column().classes("w-full q-pa-md"):
        _update_banner()
        _remote_session_banner()
        yield

    # Footer with version
    with (
        ui.footer()
        .classes("items-center justify-end q-px-md")
        .style("background-color: #0f0f1e; height: 32px;")
    ):
        ui.label(f"SP-Base v{app_version}").classes("text-caption text-grey-6")


def _update_badge() -> None:
    """Show "Update X" next to "SP-Base" when there is an Available update,
    and "Updating…" while an Update runs.

    Links to Settings. A failed check never shows here, only on Settings.
    """
    checker = get_update_check_service()
    update = get_update_service()
    holder = ui.row().classes("items-center")
    shown: list[str | None] = [None]

    def render() -> None:
        updating = update.updating()
        text = badge_text(checker.status, updating=updating)
        if text == shown[0]:
            return
        shown[0] = text
        holder.clear()
        if text is None:
            return
        colour = "orange" if updating else "teal"
        with holder, ui.link(target="/settings").classes("no-underline q-ml-sm"):
            ui.badge(text, color=colour).props('rounded data-testid="update-badge"')

    render()
    ui.timer(_UPDATE_POLL_S, render)


def _update_banner() -> None:
    """The page-wide Update banner: while an Update runs, and its outcome
    until dismissed (the dismissal is kept with the update state, so it
    holds across reloads and restarts)."""
    update = get_update_service()
    holder = ui.column().classes("w-full q-gutter-none")
    shown: list[tuple[UpdateStatus | None, Banner | None]] = [(None, None)]

    def dismiss(status: UpdateStatus) -> None:
        update.acknowledge(status)
        render()

    def render() -> None:
        status = update.status()
        current = (
            None
            if status is None
            else banner(status, acknowledged=update.acknowledged(status))
        )
        if (status, current) == shown[0]:
            return
        shown[0] = (status, current)
        holder.clear()
        if status is None or current is None:
            return
        with (
            holder,
            ui.row()
            .classes("w-full items-center q-pa-sm rounded-borders no-wrap")
            .style(f"background: {KIND_COLOURS[current.kind]}")
            .props('data-testid="update-banner"'),
        ):
            if current.busy:
                ui.spinner(size="sm", color="white")
            ui.label(current.text).classes("text-white").props(
                'data-testid="update-banner-text"'
            )
            ui.space()
            if current.dismissible:
                ui.button(icon="close", on_click=lambda: dismiss(status)).props(
                    'flat round dense color=white data-testid="update-banner-dismiss"'
                )

    render()
    ui.timer(_UPDATE_POLL_S, render)


def _remote_session_banner() -> None:
    """The page-wide "Remote session active" banner, while anyone uses the
    base through the Portal (on ``:8080`` and in the Portal's frame alike).

    Reads the live Remote sessions :class:`PortalEvents` last read from the
    agent (every 2 s), not the agent's socket itself."""
    events = get_portal_events()
    holder = ui.column().classes("w-full q-gutter-none")
    shown: list[str | None] = [None]

    def render() -> None:
        text = remote_session_banner(events.live_sessions)
        if text == shown[0]:
            return
        shown[0] = text
        holder.clear()
        if text is None:
            return
        with (
            holder,
            ui.row()
            .classes("w-full items-center q-pa-sm rounded-borders no-wrap")
            .style("background: #6a1b9a"),
        ):
            ui.icon("cloud").classes("text-white")
            ui.label(text).classes("text-white").props(
                'data-testid="remote-session-banner"'
            )

    render()
    ui.timer(_REMOTE_SESSION_POLL_S, render)


def _nav_link(label: str, path: str, icon: str, drawer: ui.left_drawer) -> None:
    """Create a navigation link in the drawer.

    Closes the drawer on click for mobile UX.

    Args:
        label: Display text for the link.
        path: Route path to navigate to.
        icon: Material icon name.
        drawer: The drawer to close on mobile after navigation.
    """
    with (
        ui.link(target=path).classes("no-underline w-full"),
        ui.row()
        .classes("items-center q-pa-sm rounded-borders w-full")
        .style("cursor: pointer; min-height: 48px"),
    ):
        ui.icon(icon).classes("text-grey-4")
        ui.label(label).classes("text-grey-2")
