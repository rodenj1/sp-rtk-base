# pyright: reportUnknownMemberType=false
# prometheus_client has incomplete type stubs
"""Prometheus metrics service for sp-rtk-base.

Maintains Prometheus Gauge/Counter objects and updates them from
``RelayStatus`` snapshots.  Unlike the relay package's MetricsCollector
(which needs direct access to live destination objects), this service
works entirely from the frozen ``RelayStatus`` dataclass that
``RelayService.get_status()`` returns.

The ``/metrics`` endpoint calls :meth:`update_from_status` on each
scrape so values are always fresh.
"""

from __future__ import annotations

import logging
import platform
import time
from collections.abc import Callable

from prometheus_client import CollectorRegistry, Gauge, ProcessCollector
from sp_rtk_base_relay.core.status import RelayStatus

from sp_rtk_base import __version__
from sp_rtk_base.models.bluetooth_link_models import (
    BluetoothLinkReading,
    BluetoothLinkVerdict,
)
from sp_rtk_base.models.config_models import InputSource
from sp_rtk_base.models.host_resources_models import HostResourcesSnapshot
from sp_rtk_base.models.level_models import LEVEL_VALUE
from sp_rtk_base.models.network_link_models import NetworkLinkSnapshot
from sp_rtk_base.models.signal_quality_models import (
    SignalQualityReading,
    SignalQualityVerdict,
)
from sp_rtk_base.services.host_resources.metrics import HostResourcesCollector
from sp_rtk_base.services.network_link.metrics import NetworkLinkCollector

logger = logging.getLogger(__name__)


class MetricsService:
    """Prometheus metrics backed by RelayStatus snapshots.

    Uses a **custom registry** so the default ``prometheus_client``
    global registry is left untouched (important for testability and
    avoiding duplicate-metric errors across service instances).

    Args:
        namespace: Prometheus metric name prefix.
        registry: Optional explicit registry.  If *None*, a new
            private registry is created.
    """

    def __init__(
        self,
        namespace: str = "sp_rtk_base",
        registry: CollectorRegistry | None = None,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self.registry = registry or CollectorRegistry(auto_describe=True)
        ns = namespace

        # ── Global gauges ─────────────────────────────────────────
        # Relay engine gauges use the sp_rtk_base_relay_* prefix
        # (the embedded relay package name), independent of this app's namespace.
        self.relay_running = Gauge(
            "sp_rtk_base_relay_running",
            "Relay engine running (1=running, 0=stopped)",
            registry=self.registry,
        )
        self.relay_uptime_seconds = Gauge(
            "sp_rtk_base_relay_uptime_seconds",
            "Relay engine uptime in seconds",
            registry=self.registry,
        )
        self.input_connected = Gauge(
            f"{ns}_input_connected",
            "Input source connection status (1=connected, 0=disconnected)",
            registry=self.registry,
        )
        self.input_bytes_received = Gauge(
            f"{ns}_input_bytes_received",
            "Total bytes received from input source",
            registry=self.registry,
        )
        self.input_seconds_since_last_data = Gauge(
            f"{ns}_input_seconds_since_last_data",
            "Seconds since last data from input source (-1 if no data yet)",
            registry=self.registry,
        )
        self.active_destinations = Gauge(
            f"{ns}_active_destinations",
            "Number of currently connected destinations",
            registry=self.registry,
        )
        self.total_destinations = Gauge(
            f"{ns}_total_destinations",
            "Total number of registered destinations",
            registry=self.registry,
        )
        self.chunks_distributed = Gauge(
            f"{ns}_chunks_distributed",
            "Total data chunks distributed to destinations",
            registry=self.registry,
        )
        self.frames_parsed = Gauge(
            f"{ns}_frames_parsed",
            "Total RTCM frames parsed",
            registry=self.registry,
        )

        # ── Per-destination gauges (labelled) ─────────────────────
        self.dest_connected = Gauge(
            f"{ns}_dest_connected",
            "Destination connection status (1=connected, 0=disconnected)",
            ["destination"],
            registry=self.registry,
        )
        self.dest_bytes_sent = Gauge(
            f"{ns}_dest_bytes_sent",
            "Total bytes sent to destination",
            ["destination"],
            registry=self.registry,
        )
        self.dest_messages_sent = Gauge(
            f"{ns}_dest_messages_sent",
            "Total messages sent to destination",
            ["destination"],
            registry=self.registry,
        )
        self.dest_messages_dropped = Gauge(
            f"{ns}_dest_messages_dropped",
            "Total messages dropped per destination",
            ["destination"],
            registry=self.registry,
        )
        self.dest_errors = Gauge(
            f"{ns}_dest_errors",
            "Total errors per destination",
            ["destination"],
            registry=self.registry,
        )
        self.dest_queue_depth = Gauge(
            f"{ns}_dest_queue_depth",
            "Current queue depth per destination",
            ["destination"],
            registry=self.registry,
        )

        # Signal Quality: exactly what the UI shows (smoothed, deadbanded),
        # from survey-in or the Relay alike.  No data: available 0, the
        # rest NaN; the series never go away.
        self.signal_quality = Gauge(
            f"{ns}_signal_quality",
            "Signal Quality verdict: 0 Good, 1 Marginal, 2 Poor (NaN: no data)",
            registry=self.registry,
        )
        # dB-Hz is a logarithmic ratio with no base-unit form, hence the suffix.
        self.signal_band_strength_dbhz = Gauge(
            f"{ns}_signal_band_strength_dbhz",
            "Band strength: mean C/N0 of the 4 strongest signals in the band (dB-Hz)",
            ["band"],
            registry=self.registry,
        )
        self.signal_usable_satellites = Gauge(
            f"{ns}_signal_usable_satellites",
            "Usable satellites: satellites with a signal at 35 dB-Hz or more",
            registry=self.registry,
        )
        self.signal_available = Gauge(
            f"{ns}_signal_available",
            "1 while there is a current Signal Snapshot, 0 when stale or no data",
            registry=self.registry,
        )
        self.update_signal_quality(None)

        # Bluetooth link strength: exactly what the dashboard shows.  NaN
        # with no reading, the Relay stopped or a non-Bluetooth Input.
        self.bluetooth_link_strength = Gauge(
            f"{ns}_bluetooth_link_strength",
            "Bluetooth link strength verdict: 0 Good, 1 Marginal, 2 Poor "
            "(NaN: no reading or no Bluetooth Input)",
            registry=self.registry,
        )
        # Relative dB, not dBm: the controller's offset from its comfortable range.
        self.bluetooth_link_median_db = Gauge(
            f"{ns}_bluetooth_link_median_db",
            "Bluetooth link strength lower median reading in relative dB, not dBm "
            "(0 = comfortable, negative = dB below it; NaN: no reading)",
            registry=self.registry,
        )
        self.update_bluetooth_link(None)

        # Input kind: info-style, the active Input profile's type; no
        # series at all without an Input profile.
        self.input_info = Gauge(
            f"{ns}_input_info",
            "Active Input profile type in the kind label (always 1; "
            "absent with no Input profile)",
            ["kind"],
            registry=self.registry,
        )

        # Build version and Python version: info-style, always present.
        self.build_info = Gauge(
            f"{ns}_build_info",
            "Installed sp-rtk-base version and the Python running it (always 1)",
            ["version", "python_version"],
            registry=self.registry,
        )
        self.build_info.labels(
            version=__version__, python_version=platform.python_version()
        ).set(1)

        # The standard process_* metrics, read from this app's own process
        # on each scrape: the one collect-on-scrape exception.
        ProcessCollector(registry=self.registry)

        # Network links: a collector that builds its series from the
        # latest snapshot, so a vanished interface's series disappear.
        self.network_links = NetworkLinkCollector(ns, wall_clock=wall_clock)
        self.registry.register(self.network_links)

        # Host resources: a collector over the host sampler's latest
        # snapshot, so a Not supported reading has no series.
        self.host_resources = HostResourcesCollector(ns, wall_clock=wall_clock)
        self.registry.register(self.host_resources)

        logger.info("MetricsService initialized (namespace=%s)", ns)

    # ──────────────────────────────────────────────────────────────
    # Update methods
    # ──────────────────────────────────────────────────────────────

    def update_from_status(self, status: RelayStatus) -> None:
        """Refresh all Prometheus metrics from a RelayStatus snapshot.

        Args:
            status: Frozen RelayStatus from ``RelayService.get_status()``.
        """
        # Global
        self.relay_running.set(1 if status.running else 0)
        self.relay_uptime_seconds.set(status.uptime_seconds or 0.0)
        self.input_connected.set(1 if status.input.connected else 0)
        self.input_bytes_received.set(status.input.bytes_received)
        self.input_seconds_since_last_data.set(status.input.seconds_since_last_data)
        self.active_destinations.set(status.active_destination_count)
        self.total_destinations.set(status.total_destination_count)
        self.chunks_distributed.set(status.chunks_distributed)
        self.frames_parsed.set(status.frames_parsed)

        # Per-destination: cleared first, so a destination the Relay no
        # longer has doesn't keep its last values (rtk_development#232).
        self._clear_destinations()
        for dest in status.destinations:
            name = dest.name
            self.dest_connected.labels(destination=name).set(1 if dest.connected else 0)
            self.dest_bytes_sent.labels(destination=name).set(dest.bytes_sent)
            self.dest_messages_sent.labels(destination=name).set(dest.messages_sent)
            self.dest_messages_dropped.labels(destination=name).set(
                dest.messages_dropped
            )
            self.dest_errors.labels(destination=name).set(dest.errors)
            self.dest_queue_depth.labels(destination=name).set(dest.queue_depth)

    def _clear_destinations(self) -> None:
        """Drop every per-destination series."""
        for gauge in (
            self.dest_connected,
            self.dest_bytes_sent,
            self.dest_messages_sent,
            self.dest_messages_dropped,
            self.dest_errors,
            self.dest_queue_depth,
        ):
            gauge.clear()

    def update_signal_quality(self, reading: SignalQualityReading | None) -> None:
        """Set the Signal Quality gauges from *reading* (``None``: no data)."""
        nan = float("nan")
        if isinstance(reading, SignalQualityVerdict):
            self.signal_available.set(1)
            self.signal_quality.set(LEVEL_VALUE[reading.level])
            for band, value in (
                ("L1", reading.l1_strength_dbhz),
                ("L2", reading.l2_strength_dbhz),
            ):
                self.signal_band_strength_dbhz.labels(band=band).set(
                    nan if value is None else value
                )
            self.signal_usable_satellites.set(reading.usable_satellites)
            return
        self.signal_available.set(0)
        self.signal_quality.set(nan)
        for band in ("L1", "L2"):
            self.signal_band_strength_dbhz.labels(band=band).set(nan)
        self.signal_usable_satellites.set(nan)

    def update_bluetooth_link(self, reading: BluetoothLinkReading | None) -> None:
        """Set the Bluetooth link gauges from *reading* (``None``: no Bluetooth Input)."""
        if isinstance(reading, BluetoothLinkVerdict):
            self.bluetooth_link_strength.set(LEVEL_VALUE[reading.level])
            self.bluetooth_link_median_db.set(reading.median_db)
            return
        self.bluetooth_link_strength.set(float("nan"))
        self.bluetooth_link_median_db.set(float("nan"))

    def update_input_kind(self, kind: InputSource | None) -> None:
        """Export the Input profile type *kind* (``None``: no Input profile)."""
        self.input_info.clear()
        if kind is not None:
            self.input_info.labels(kind=kind).set(1)

    def update_network_links(self, snapshot: NetworkLinkSnapshot) -> None:
        """Export the Network link *snapshot* (it never samples)."""
        self.network_links.update(snapshot)

    def update_host_resources(self, snapshot: HostResourcesSnapshot) -> None:
        """Export the Host resources *snapshot* (it never samples)."""
        self.host_resources.update(snapshot)

    def update_idle(self) -> None:
        """Reset metrics to idle/stopped state.

        Called when the relay engine is not running so the ``/metrics``
        endpoint still returns valid Prometheus data with zeroed gauges.
        The per-destination gauges have no series: a stopped Relay has no
        destinations.
        """
        self.relay_running.set(0)
        self.relay_uptime_seconds.set(0)
        self.input_connected.set(0)
        self.input_bytes_received.set(0)
        self.input_seconds_since_last_data.set(-1)
        self.active_destinations.set(0)
        self.total_destinations.set(0)
        self.chunks_distributed.set(0)
        self.frames_parsed.set(0)
        self._clear_destinations()
