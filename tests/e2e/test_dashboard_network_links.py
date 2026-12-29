"""End-to-end: the dashboard's Network card.

The server's Network link sampler reads a fake host
(``SP_RTK_BASE_FAKE_NETWORK_LINKS``): the test writes a raw host reading
and the real monitor makes the snapshot the card shows, within a 2 s
sample and a 2 s refresh.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from sp_rtk_base.models.network_link_models import (
    AddressReading,
    Counters,
    EgressReading,
    HostReading,
    InterfaceReading,
    StationReading,
    WifiReading,
)
from tests.e2e.hover import (
    expect_no_tooltip_on_hover,
    expect_tooltip_gone_while_hovered,
    hover_when_still,
)

# Two samples and a refresh, with room to spare.
SOON_MS = 8000
# Past the 6 s No reading limit, plus a sample and a refresh.
NO_READING_MS = 15000
# dBm is shown with a true minus sign (U+2212).
MINUS = "\u2212"

ETH0 = InterfaceReading(
    name="eth0",
    kind="ethernet",
    operstate="up",
    carrier=True,
    speed_mbps=100,
    full_duplex=True,
    counters=Counters(
        rx_bytes=5000, rx_errors=2, tx_errors=1, rx_drops=1200, tx_drops=34
    ),
)
WLAN0 = InterfaceReading(name="wlan0", kind="wifi", operstate="up")
WLAN0_ASSOCIATED = WifiReading(
    interface="wlan0",
    mode="station",
    wiphy=0,
    frequency_mhz=5745,
    ssid="Test",
    station=StationReading(
        bssid="02:00:00:00:00:01",
        signal_dbm=-55,
        tx_bitrate_bps=325_000_000,
        rx_bitrate_bps=433_300_000,
        tx_failed=11,
    ),
)
ADDRESSES = (
    AddressReading(interface="eth0", address="192.0.2.10", prefixlen=24),
    AddressReading(interface="eth0", address="2001:db8::10", prefixlen=64),
    AddressReading(interface="wlan0", address="192.0.2.20", prefixlen=24),
)


def _write(path: Path, reading: HostReading) -> None:
    path.write_text(reading.model_dump_json())


def _expect_wlan0_only(page: Page) -> None:
    """Wait out the last test's links: the page may open on the server's
    previous sample, and the sample that drops eth0 re-creates the columns,
    detaching whatever a hover is holding."""
    expect(page.get_by_test_id("network-link-eth0")).to_have_count(0, timeout=SOON_MS)


def _expect_wifi_details_dashed(page: Page) -> None:
    """wlan0's Wi-Fi link, network, band and bitrate read "—", with no
    old value left showing."""
    card = page.get_by_test_id("network-card")
    for field, old_value in (
        ("strength", "Good"),
        ("network", "Test"),
        ("band", "GHz"),
        ("bitrate", "Mbit/s"),
    ):
        metric = card.get_by_test_id(f"network-link-wlan0-{field}")
        expect(metric).to_contain_text("—")
        expect(metric).not_to_contain_text(old_value)


@pytest.mark.e2e
def test_both_links_with_the_wifi_uplink_listed_first(
    page: Page, base_url: str, network_links: Path
) -> None:
    _write(
        network_links,
        HostReading(
            interfaces=(ETH0, WLAN0),
            addresses=ADDRESSES,
            egress=EgressReading(source="192.0.2.20"),
            wifi=(WLAN0_ASSOCIATED,),
        ),
    )
    page.goto(f"{base_url}/")

    card = page.get_by_test_id("network-card")
    expect(card.get_by_test_id("network-uplink")).to_have_text(
        "Wi-Fi (wlan0)", timeout=SOON_MS
    )
    # A Wi-Fi-only reading left by an earlier test has the same Uplink, so
    # wait for this reading's two links before reading anything else.
    links = card.locator(
        "[data-testid=network-link-wlan0], [data-testid=network-link-eth0]"
    )
    expect(links).to_have_count(2, timeout=SOON_MS)
    # The Uplink comes first.
    expect(links.nth(0)).to_have_attribute("data-testid", "network-link-wlan0")
    expect(links.nth(1)).to_have_attribute("data-testid", "network-link-eth0")
    expect(card).to_contain_text(
        "Link health only: whether the caster and Portal are reachable "
        "shows under Destinations."
    )
    expect(card.get_by_test_id("network-freshness")).to_contain_text("Updated")
    expect(card.get_by_test_id("network-link-wlan0-uplink")).to_have_text("Uplink")
    expect(card.get_by_test_id("network-link-eth0-uplink")).to_be_hidden()
    wlan0 = card.get_by_test_id("network-link-wlan0")
    eth0 = card.get_by_test_id("network-link-eth0")
    expect(wlan0).to_contain_text("Wi-Fi · wlan0")
    expect(wlan0.get_by_test_id("network-link-wlan0-state")).to_have_text("Connected")
    expect(wlan0.get_by_test_id("network-link-wlan0-address")).to_contain_text(
        "192.0.2.20/24"
    )
    expect(wlan0.get_by_test_id("network-link-wlan0-speed")).to_be_hidden()
    strength = wlan0.get_by_test_id("network-link-wlan0-strength")
    expect(strength).to_contain_text("Wi-Fi link")
    expect(strength).to_contain_text("Good")
    expect(strength).to_contain_text(f"{MINUS}55 dBm")
    expect(wlan0.get_by_test_id("network-link-wlan0-network")).to_contain_text("Test")
    expect(wlan0.get_by_test_id("network-link-wlan0-network")).to_contain_text(
        "02:00:00:00:00:01"
    )
    expect(wlan0.get_by_test_id("network-link-wlan0-band")).to_contain_text("5 GHz")
    expect(wlan0.get_by_test_id("network-link-wlan0-band")).to_contain_text("5745 MHz")
    expect(wlan0.get_by_test_id("network-link-wlan0-bitrate")).to_contain_text(
        "↑325 ↓433.3 Mbit/s"
    )
    expect(wlan0.get_by_test_id("network-link-wlan0-counters")).to_contain_text(
        "11 failed sends"
    )
    expect(eth0.get_by_test_id("network-link-eth0-network")).to_be_hidden()
    expect(eth0).to_contain_text("Ethernet · eth0")
    expect(eth0.get_by_test_id("network-link-eth0-state")).to_have_text("Connected")
    expect(eth0.get_by_test_id("network-link-eth0-speed")).to_contain_text("100 Mbit/s")
    expect(eth0.get_by_test_id("network-link-eth0-speed")).to_contain_text(
        "Full duplex"
    )
    expect(eth0.get_by_test_id("network-link-eth0-address")).to_contain_text(
        "2001:db8::10/64"
    )
    expect(eth0.get_by_test_id("network-link-eth0-traffic")).to_contain_text(
        "↓0 B/s ↑0 B/s", timeout=SOON_MS
    )
    expect(eth0.get_by_test_id("network-link-eth0-counters")).to_contain_text(
        "3 / 1,234"
    )
    expect(eth0.get_by_test_id("network-link-eth0-counters")).to_contain_text(
        "0 link changes"
    )


@pytest.mark.e2e
def test_wifi_only_shows_the_one_link_as_the_uplink(
    page: Page, base_url: str, network_links: Path
) -> None:
    _write(
        network_links,
        HostReading(
            interfaces=(WLAN0,),
            addresses=ADDRESSES,
            egress=EgressReading(source="192.0.2.20"),
            wifi=(WLAN0_ASSOCIATED,),
        ),
    )
    page.goto(f"{base_url}/")

    card = page.get_by_test_id("network-card")
    expect(card.get_by_test_id("network-uplink")).to_have_text(
        "Wi-Fi (wlan0)", timeout=SOON_MS
    )
    expect(card.get_by_test_id("network-link-eth0")).to_have_count(0)
    wlan0 = card.get_by_test_id("network-link-wlan0")
    expect(wlan0.get_by_test_id("network-link-wlan0-uplink")).to_have_text("Uplink")
    expect(wlan0.get_by_test_id("network-link-wlan0-state")).to_have_text("Connected")
    strength = wlan0.get_by_test_id("network-link-wlan0-strength")
    expect(strength).to_contain_text("Good")
    expect(strength).to_contain_text(f"{MINUS}55 dBm")
    expect(wlan0.get_by_test_id("network-link-wlan0-network")).to_contain_text("Test")
    expect(wlan0.get_by_test_id("network-link-wlan0-address")).to_contain_text(
        "192.0.2.20/24"
    )


@pytest.mark.e2e
def test_no_uplink_when_links_are_up_but_nothing_routes(
    page: Page, base_url: str, network_links: Path
) -> None:
    _write(
        network_links,
        HostReading(
            interfaces=(ETH0, WLAN0),
            addresses=ADDRESSES,
            egress=EgressReading(source=None),
            wifi=(WLAN0_ASSOCIATED,),
        ),
    )
    page.goto(f"{base_url}/")

    card = page.get_by_test_id("network-card")
    expect(card.get_by_test_id("network-uplink")).to_have_text(
        "No Uplink", timeout=SOON_MS
    )
    expect(card.get_by_test_id("network-link-eth0-state")).to_have_text("Connected")
    expect(card.get_by_test_id("network-link-wlan0-state")).to_have_text("Connected")
    expect(card.get_by_text("Uplink", exact=True).filter(visible=True)).to_have_count(0)


@pytest.mark.e2e
def test_a_sampler_with_no_reading_shows_every_value_as_a_dash_but_the_counters(
    page: Page, base_url: str, network_links: Path
) -> None:
    _write(
        network_links,
        HostReading(
            interfaces=(ETH0, WLAN0),
            addresses=ADDRESSES,
            egress=EgressReading(source="192.0.2.10"),
            wifi=(WLAN0_ASSOCIATED,),
        ),
    )
    page.goto(f"{base_url}/")
    card = page.get_by_test_id("network-card")
    # An earlier test's reading can still be fresh, with the same band and
    # traffic but no Ethernet speed. Only this reading gives eth0 a speed,
    # so wait for it before the readings stop: a link that never gave its
    # speed has it Not supported (hidden), not "—".
    expect(card.get_by_test_id("network-link-eth0-speed")).to_contain_text(
        "100 Mbit/s", timeout=SOON_MS
    )
    expect(card.get_by_test_id("network-link-wlan0-band")).to_contain_text(
        "5 GHz", timeout=SOON_MS
    )
    expect(card.get_by_test_id("network-link-eth0-traffic")).to_contain_text(
        "↓0 B/s", timeout=SOON_MS
    )

    # The readings stop.
    network_links.unlink()

    expect(card.get_by_test_id("network-freshness")).to_contain_text(
        "No reading for", timeout=NO_READING_MS
    )
    expect(card.get_by_test_id("network-uplink")).to_have_text("No reading")
    expect(card.get_by_test_id("network-link-eth0-state")).to_contain_text("No reading")
    for field in ("speed", "address", "traffic"):
        metric = card.get_by_test_id(f"network-link-eth0-{field}")
        expect(metric).to_contain_text("—")
    expect(card.get_by_test_id("network-link-eth0-speed")).not_to_contain_text("Mbit/s")
    expect(card.get_by_test_id("network-link-eth0-address")).not_to_contain_text(
        "192.0.2.10"
    )
    expect(card.get_by_test_id("network-link-eth0-counters")).to_contain_text(
        "3 / 1,234"
    )
    _expect_wifi_details_dashed(page)
    expect(card.get_by_test_id("network-link-wlan0-counters")).to_contain_text(
        "11 failed sends"
    )


@pytest.mark.e2e
def test_the_setup_access_point_shows_wifi_disconnected_with_its_reason(
    page: Page, base_url: str, network_links: Path
) -> None:
    def reading(wifi: WifiReading) -> HostReading:
        return HostReading(
            interfaces=(WLAN0,),
            addresses=ADDRESSES,
            egress=EgressReading(source=None),
            wifi=(wifi,),
        )

    # The server keeps a link's history (its link changes) across gaps in
    # the readings, so wlan0 may still carry an earlier test's changes. A
    # reading without it clears that: wait until it has gone.
    _write(
        network_links,
        HostReading(
            interfaces=(ETH0,), addresses=ADDRESSES, egress=EgressReading(source=None)
        ),
    )
    page.goto(f"{base_url}/")
    card = page.get_by_test_id("network-card")
    expect(card.get_by_test_id("network-link-eth0-state")).to_have_text(
        "Connected", timeout=SOON_MS
    )
    expect(card.get_by_test_id("network-link-wlan0")).to_have_count(0)

    _write(network_links, reading(WLAN0_ASSOCIATED))
    expect(card.get_by_test_id("network-link-wlan0-network")).to_contain_text(
        "Test", timeout=SOON_MS
    )

    _write(
        network_links,
        reading(WLAN0_ASSOCIATED.model_copy(update={"mode": "ap", "station": None})),
    )

    state = card.get_by_test_id("network-link-wlan0-state")
    expect(state).to_contain_text("Disconnected", timeout=SOON_MS)
    expect(state).to_contain_text("The setup access point is on.")
    _expect_wifi_details_dashed(page)
    expect(card.get_by_test_id("network-link-wlan0-counters")).to_contain_text(
        "1 link change · 11 failed sends"
    )


@pytest.mark.e2e
def test_a_disconnected_wifi_link_shows_a_dash_with_why_on_hover(
    page: Page, base_url: str, network_links: Path
) -> None:
    def reading(interface: InterfaceReading, wifi: WifiReading) -> HostReading:
        return HostReading(
            interfaces=(interface,),
            addresses=ADDRESSES,
            egress=EgressReading(source=None),
            wifi=(wifi,),
        )

    _write(network_links, reading(WLAN0, WLAN0_ASSOCIATED))
    page.goto(f"{base_url}/")
    strength = page.get_by_test_id("network-link-wlan0-strength")
    _expect_wlan0_only(page)
    expect(strength).to_contain_text("Good", timeout=SOON_MS)

    _write(
        network_links,
        reading(
            WLAN0.model_copy(update={"operstate": "dormant"}),
            WLAN0_ASSOCIATED.model_copy(update={"station": None}),
        ),
    )

    expect(strength).to_contain_text("—", timeout=SOON_MS)
    expect(strength).not_to_contain_text("dBm")
    hover_when_still(strength)
    expect(page.locator(".q-tooltip")).to_have_text("Wi-Fi is disconnected.")

    # Reconnected while still hovered: the reason goes, leaving no bubble.
    _write(network_links, reading(WLAN0, WLAN0_ASSOCIATED))
    expect(strength).to_contain_text("Good", timeout=SOON_MS)
    expect_tooltip_gone_while_hovered(strength)
    # Nor does hovering again open one.
    expect_no_tooltip_on_hover(strength)


@pytest.mark.e2e
@pytest.mark.parametrize("field", ["traffic", "address", "counters", "network"])
def test_a_metric_with_nothing_to_explain_shows_no_tooltip_on_hover(
    page: Page, base_url: str, network_links: Path, field: str
) -> None:
    """An empty grey tooltip bubble opened on hover (sp-rtk-base#303)."""
    _write(
        network_links,
        HostReading(
            interfaces=(WLAN0,),
            addresses=ADDRESSES,
            egress=EgressReading(source="192.0.2.20"),
            wifi=(WLAN0_ASSOCIATED,),
        ),
    )
    page.goto(f"{base_url}/")
    metric = page.get_by_test_id(f"network-link-wlan0-{field}")
    _expect_wlan0_only(page)
    expect(page.get_by_test_id("network-link-wlan0-strength")).to_contain_text(
        "Good", timeout=SOON_MS
    )
    expect_no_tooltip_on_hover(metric)
