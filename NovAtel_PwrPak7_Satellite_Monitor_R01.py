#!/usr/bin/env python3
"""
NovAtel PwrPak7 GNSS Satellite Monitor
--------------------------------------
User-friendly TRACKSTATA monitor for NovAtel OEM7/PwrPak7 receivers.

Default connection:
    Port: COM14
    Baud: 115200

Dependency:
    pip install pyserial

The application requests:
    LOG TRACKSTATA ONTIME 1

It hides idle hardware channels by default and displays only useful,
currently observed GNSS signals.
"""

from __future__ import annotations

import csv
import queue
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

try:
    import serial
    from serial import SerialException
    from serial.tools import list_ports
except ImportError as exc:
    raise SystemExit(
        "PySerial is not installed.\n\n"
        "Open Command Prompt and run:\n"
        "    py -m pip install pyserial"
    ) from exc


APP_TITLE = "NovAtel PwrPak7 GNSS Satellite Monitor"
APP_VERSION = "R01"
DEFAULT_PORT = "COM14"
DEFAULT_BAUD = "115200"
TRACKSTAT_COMMAND = "LOG TRACKSTATA ONTIME 1"
UNLOG_COMMAND = "UNLOG TRACKSTATA"


SYSTEM_NAMES = {
    0: "GPS",
    1: "GLONASS",
    2: "SBAS",
    3: "Galileo",
    4: "BeiDou",
    5: "QZSS",
    6: "NavIC",
    7: "Other",
}

SIGNAL_NAMES = {
    0: {
        0: "L1 C/A",
        5: "L2 P",
        9: "L2 P(Y)",
        14: "L5 Q",
        16: "L1C P",
        17: "L2C M",
    },
    1: {
        0: "G1 C/A",
        1: "G2 C/A",
        5: "G2 P",
        6: "G3 Q",
    },
    2: {
        0: "L1 C/A",
        6: "L5 I",
    },
    3: {
        2: "E1 C",
        6: "E6 B",
        7: "E6 C",
        12: "E5a Q",
        17: "E5b Q",
        20: "E5 AltBOC Q",
    },
    4: {
        0: "B1I D1",
        1: "B2I D1",
        2: "B3I D1",
        4: "B1I D2",
        5: "B2I D2",
        6: "B3I D2",
        7: "B1C P",
        9: "B2a P",
        11: "B2b I",
    },
    5: {
        0: "L1 C/A",
        14: "L5 Q",
        16: "L1C P",
        17: "L2C M",
        27: "L6 P",
        28: "L6 D",
    },
    6: {
        0: "L5 SPS",
    },
    7: {
        19: "L-Band",
    },
}

TRACKING_STATES = {
    0: "Idle",
    1: "Sky search",
    2: "Wide pull-in",
    3: "Narrow pull-in",
    4: "PLL tracking",
    6: "Channel steering",
    7: "FLL tracking",
    9: "Channel alignment",
    10: "Code search",
    11: "Aided PLL",
    21: "Code sweep",
    23: "Side-peak check",
    24: "FFT sky search",
}


@dataclass(frozen=True)
class Observation:
    system_id: int
    constellation: str
    prn: int
    glofreq: int
    signal_type: int
    signal: str
    tracking_word: int
    tracking_state: int
    tracking_state_name: str
    pseudorange_m: float
    doppler_hz: float
    cno_dbhz: float
    locktime_s: float
    psr_residual_m: float
    reject_status: str
    psr_weight: float
    phase_locked: bool
    parity_known: bool
    code_locked: bool
    primary: bool
    grouped: bool

    @property
    def satellite_key(self) -> tuple[int, int]:
        return self.system_id, self.prn

    @property
    def is_active(self) -> bool:
        # TRACKSTAT PRN zero is idle, except GLONASS is determined by state.
        if self.system_id == 1:
            return self.tracking_state != 0
        return self.prn != 0 and self.tracking_state != 0

    @property
    def quality(self) -> str:
        if not self.is_active:
            return "IDLE"
        if self.code_locked and self.phase_locked and self.cno_dbhz >= 35.0:
            return "GOOD"
        if self.code_locked and self.cno_dbhz >= 25.0:
            return "MARGINAL"
        return "SEARCHING"


@dataclass(frozen=True)
class TrackstatMessage:
    solution_status: str
    position_type: str
    cutoff_deg: float
    channel_count: int
    observations: tuple[Observation, ...]
    received_at: datetime


def safe_float(value: str, default: float = 0.0) -> float:
    try:
        return float(value.strip())
    except (TypeError, ValueError):
        return default


def safe_int(value: str, default: int = 0, base: int = 10) -> int:
    try:
        return int(value.strip(), base)
    except (TypeError, ValueError):
        return default


def decode_tracking_word(word_text: str) -> dict[str, object]:
    word = safe_int(word_text, 0, 16)
    tracking_state = word & 0x1F
    system_id = (word >> 16) & 0x07
    signal_type = (word >> 21) & 0x1F

    return {
        "word": word,
        "tracking_state": tracking_state,
        "tracking_state_name": TRACKING_STATES.get(
            tracking_state, f"State {tracking_state}"
        ),
        "system_id": system_id,
        "constellation": SYSTEM_NAMES.get(system_id, f"System {system_id}"),
        "signal_type": signal_type,
        "signal": SIGNAL_NAMES.get(system_id, {}).get(
            signal_type, f"Signal {signal_type}"
        ),
        "phase_locked": bool(word & (1 << 10)),
        "parity_known": bool(word & (1 << 11)),
        "code_locked": bool(word & (1 << 12)),
        "grouped": bool(word & (1 << 20)),
        "primary": bool(word & (1 << 27)),
    }


def parse_trackstata(line: str) -> Optional[TrackstatMessage]:
    """
    Parse one complete NovAtel TRACKSTATA message.

    Expected payload:
      solution status, position type, cutoff, channel count,
      then ten fields for each hardware channel.
    """
    text = line.strip()

    if not text:
        return None

    upper = text.upper()
    if "TRACKSTAT" not in upper or ";" not in text:
        return None

    try:
        _header, payload = text.split(";", 1)
    except ValueError:
        return None

    # Remove the ASCII CRC, which begins after the final asterisk.
    payload = payload.split("*", 1)[0].strip()
    fields = next(csv.reader([payload], skipinitialspace=True))

    if len(fields) < 4:
        return None

    solution_status = fields[0].strip()
    position_type = fields[1].strip()
    cutoff_deg = safe_float(fields[2])
    channel_count = safe_int(fields[3])

    record_width = 10
    required_fields = 4 + channel_count * record_width
    if len(fields) < required_fields:
        # A partial serial message should be ignored rather than displayed.
        return None

    observations: list[Observation] = []

    for channel_index in range(channel_count):
        start = 4 + channel_index * record_width
        record = fields[start : start + record_width]

        prn = safe_int(record[0])
        glofreq = safe_int(record[1])
        decoded = decode_tracking_word(record[2])

        observations.append(
            Observation(
                system_id=int(decoded["system_id"]),
                constellation=str(decoded["constellation"]),
                prn=prn,
                glofreq=glofreq,
                signal_type=int(decoded["signal_type"]),
                signal=str(decoded["signal"]),
                tracking_word=int(decoded["word"]),
                tracking_state=int(decoded["tracking_state"]),
                tracking_state_name=str(decoded["tracking_state_name"]),
                pseudorange_m=safe_float(record[3]),
                doppler_hz=safe_float(record[4]),
                cno_dbhz=safe_float(record[5]),
                locktime_s=safe_float(record[6]),
                psr_residual_m=safe_float(record[7]),
                reject_status=record[8].strip(),
                psr_weight=safe_float(record[9]),
                phase_locked=bool(decoded["phase_locked"]),
                parity_known=bool(decoded["parity_known"]),
                code_locked=bool(decoded["code_locked"]),
                primary=bool(decoded["primary"]),
                grouped=bool(decoded["grouped"]),
            )
        )

    return TrackstatMessage(
        solution_status=solution_status,
        position_type=position_type,
        cutoff_deg=cutoff_deg,
        channel_count=channel_count,
        observations=tuple(observations),
        received_at=datetime.now(),
    )


class ReceiverWorker(threading.Thread):
    def __init__(
        self,
        port: str,
        baudrate: int,
        event_queue: queue.Queue,
        stop_event: threading.Event,
    ) -> None:
        super().__init__(daemon=True)
        self.port = port
        self.baudrate = baudrate
        self.event_queue = event_queue
        self.stop_event = stop_event
        self.receiver: Optional[serial.Serial] = None

    def emit(self, event_type: str, payload: object = None) -> None:
        self.event_queue.put((event_type, payload))

    def run(self) -> None:
        try:
            self.receiver = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=1.5,
                write_timeout=2.0,
            )

            self.receiver.reset_input_buffer()
            self.receiver.reset_output_buffer()
            self.receiver.write(b"\r\n")
            self.receiver.flush()
            time.sleep(0.25)

            self.receiver.write((TRACKSTAT_COMMAND + "\r\n").encode("ascii"))
            self.receiver.flush()

            self.emit("connected", (self.port, self.baudrate))

            while not self.stop_event.is_set():
                raw = self.receiver.readline()
                if not raw:
                    continue

                line = raw.decode("ascii", errors="replace").strip()
                if not line:
                    continue

                message = parse_trackstata(line)
                if message is not None:
                    self.emit("trackstat", message)
                elif line.upper().startswith(("<ERROR", "ERROR")):
                    self.emit("receiver_error", line)

        except SerialException as exc:
            self.emit("error", str(exc))
        except Exception as exc:
            self.emit("error", f"{type(exc).__name__}: {exc}")
        finally:
            if self.receiver is not None:
                try:
                    if self.receiver.is_open:
                        self.receiver.write((UNLOG_COMMAND + "\r\n").encode("ascii"))
                        self.receiver.flush()
                        time.sleep(0.1)
                        self.receiver.close()
                except Exception:
                    pass
            self.emit("disconnected")


class SatelliteMonitorApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()

        self.title(f"{APP_TITLE} {APP_VERSION}")
        self.geometry("1460x820")
        self.minsize(1100, 650)

        self.event_queue: queue.Queue = queue.Queue()
        self.stop_event = threading.Event()
        self.worker: Optional[ReceiverWorker] = None
        self.latest_message: Optional[TrackstatMessage] = None

        self.port_var = tk.StringVar(value=DEFAULT_PORT)
        self.baud_var = tk.StringVar(value=DEFAULT_BAUD)
        self.show_idle_var = tk.BooleanVar(value=False)
        self.primary_only_var = tk.BooleanVar(value=False)
        self.constellation_filter_var = tk.StringVar(value="All")
        self.status_text_var = tk.StringVar(value="DISCONNECTED")
        self.solution_var = tk.StringVar(value="Solution: --")
        self.position_var = tk.StringVar(value="Position type: --")
        self.updated_var = tk.StringVar(value="Last update: --")
        self.summary_var = tk.StringVar(value="Waiting for receiver data")

        self._configure_style()
        self._build_ui()
        self.refresh_ports()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self.process_events)

    def _configure_style(self) -> None:
        style = ttk.Style(self)
        available_themes = style.theme_names()
        if "vista" in available_themes:
            style.theme_use("vista")
        elif "clam" in available_themes:
            style.theme_use("clam")

        default_font = ("Segoe UI", 10)
        heading_font = ("Segoe UI Semibold", 10)
        style.configure(".", font=default_font)
        style.configure("Treeview", rowheight=27, font=default_font)
        style.configure("Treeview.Heading", font=heading_font)
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 18))
        style.configure("Metric.TLabel", font=("Segoe UI Semibold", 12))
        style.configure("Status.TLabel", font=("Segoe UI Semibold", 11))
        style.configure("Connect.TButton", font=("Segoe UI Semibold", 10))

    def _build_ui(self) -> None:
        header = ttk.Frame(self, padding=(14, 12))
        header.pack(fill="x")

        title_block = ttk.Frame(header)
        title_block.pack(side="left", fill="x", expand=True)

        ttk.Label(
            title_block,
            text="NovAtel PwrPak7 GNSS Satellite Monitor",
            style="Title.TLabel",
        ).pack(anchor="w")
        ttk.Label(
            title_block,
            text=(
                "Live TRACKSTAT view with idle receiver channels hidden by default"
            ),
        ).pack(anchor="w", pady=(2, 0))

        connection = ttk.LabelFrame(header, text="Receiver Connection", padding=10)
        connection.pack(side="right")

        ttk.Label(connection, text="Port").grid(row=0, column=0, padx=(0, 5))
        self.port_combo = ttk.Combobox(
            connection,
            textvariable=self.port_var,
            width=11,
            state="normal",
        )
        self.port_combo.grid(row=0, column=1, padx=(0, 8))

        ttk.Button(
            connection,
            text="Refresh",
            command=self.refresh_ports,
            width=9,
        ).grid(row=0, column=2, padx=(0, 12))

        ttk.Label(connection, text="Baud").grid(row=0, column=3, padx=(0, 5))
        self.baud_combo = ttk.Combobox(
            connection,
            textvariable=self.baud_var,
            width=10,
            state="readonly",
            values=("9600", "19200", "38400", "57600", "115200", "230400", "460800"),
        )
        self.baud_combo.grid(row=0, column=4, padx=(0, 12))

        self.connect_button = ttk.Button(
            connection,
            text="Connect",
            command=self.connect_receiver,
            style="Connect.TButton",
            width=12,
        )
        self.connect_button.grid(row=0, column=5, padx=(0, 6))

        self.disconnect_button = ttk.Button(
            connection,
            text="Disconnect",
            command=self.disconnect_receiver,
            state="disabled",
            width=12,
        )
        self.disconnect_button.grid(row=0, column=6)

        status_panel = ttk.Frame(self, padding=(14, 0, 14, 10))
        status_panel.pack(fill="x")

        indicator_frame = ttk.LabelFrame(
            status_panel, text="Communication", padding=(12, 8)
        )
        indicator_frame.pack(side="left", padx=(0, 8), fill="y")

        self.indicator = tk.Canvas(
            indicator_frame,
            width=26,
            height=26,
            highlightthickness=0,
            background=self.cget("background"),
        )
        self.indicator.pack(side="left", padx=(0, 8))
        self.indicator_circle = self.indicator.create_oval(
            4, 4, 22, 22, fill="#8a8a8a", outline="#666666"
        )
        ttk.Label(
            indicator_frame,
            textvariable=self.status_text_var,
            style="Status.TLabel",
        ).pack(side="left")

        solution_frame = ttk.LabelFrame(
            status_panel, text="Navigation Status", padding=(12, 8)
        )
        solution_frame.pack(side="left", padx=(0, 8), fill="both", expand=True)

        ttk.Label(
            solution_frame, textvariable=self.solution_var, style="Metric.TLabel"
        ).grid(row=0, column=0, sticky="w", padx=(0, 24))
        ttk.Label(
            solution_frame, textvariable=self.position_var, style="Metric.TLabel"
        ).grid(row=0, column=1, sticky="w", padx=(0, 24))
        ttk.Label(solution_frame, textvariable=self.updated_var).grid(
            row=0, column=2, sticky="e"
        )
        solution_frame.columnconfigure(2, weight=1)

        summary_frame = ttk.LabelFrame(
            status_panel, text="Observed Satellites", padding=(12, 8)
        )
        summary_frame.pack(side="right", fill="both")
        ttk.Label(
            summary_frame, textvariable=self.summary_var, style="Metric.TLabel"
        ).pack()

        controls = ttk.Frame(self, padding=(14, 0, 14, 8))
        controls.pack(fill="x")

        ttk.Label(controls, text="Constellation").pack(side="left")
        constellation_combo = ttk.Combobox(
            controls,
            textvariable=self.constellation_filter_var,
            state="readonly",
            width=13,
            values=(
                "All",
                "GPS",
                "GLONASS",
                "Galileo",
                "BeiDou",
                "QZSS",
                "SBAS",
                "NavIC",
                "Other",
            ),
        )
        constellation_combo.pack(side="left", padx=(6, 18))
        constellation_combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh_table())

        ttk.Checkbutton(
            controls,
            text="Show idle hardware channels",
            variable=self.show_idle_var,
            command=self.refresh_table,
        ).pack(side="left", padx=(0, 18))

        ttk.Checkbutton(
            controls,
            text="Primary signals only",
            variable=self.primary_only_var,
            command=self.refresh_table,
        ).pack(side="left", padx=(0, 18))

        ttk.Button(
            controls,
            text="Export Current View to CSV",
            command=self.export_csv,
        ).pack(side="right")

        table_frame = ttk.Frame(self, padding=(14, 0, 14, 8))
        table_frame.pack(fill="both", expand=True)

        columns = (
            "quality",
            "constellation",
            "prn",
            "signal",
            "cno",
            "locktime",
            "doppler",
            "code",
            "phase",
            "state",
            "reject",
            "psr",
        )
        self.tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
        )

        headings = {
            "quality": "Status",
            "constellation": "Constellation",
            "prn": "PRN / Slot",
            "signal": "Signal",
            "cno": "C/N₀ (dB-Hz)",
            "locktime": "Lock Time (s)",
            "doppler": "Doppler (Hz)",
            "code": "Code Lock",
            "phase": "Phase Lock",
            "state": "Tracking State",
            "reject": "Observation Status",
            "psr": "Pseudorange (m)",
        }
        widths = {
            "quality": 90,
            "constellation": 105,
            "prn": 90,
            "signal": 110,
            "cno": 105,
            "locktime": 105,
            "doppler": 105,
            "code": 90,
            "phase": 90,
            "state": 135,
            "reject": 145,
            "psr": 145,
        }

        for column in columns:
            anchor = "center"
            if column in {"signal", "state", "reject"}:
                anchor = "w"
            if column in {"doppler", "psr"}:
                anchor = "e"
            self.tree.heading(column, text=headings[column])
            self.tree.column(
                column,
                width=widths[column],
                minwidth=70,
                stretch=column in {"signal", "state", "reject"},
                anchor=anchor,
            )

        vertical_scroll = ttk.Scrollbar(
            table_frame, orient="vertical", command=self.tree.yview
        )
        horizontal_scroll = ttk.Scrollbar(
            table_frame, orient="horizontal", command=self.tree.xview
        )
        self.tree.configure(
            yscrollcommand=vertical_scroll.set,
            xscrollcommand=horizontal_scroll.set,
        )

        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical_scroll.grid(row=0, column=1, sticky="ns")
        horizontal_scroll.grid(row=1, column=0, sticky="ew")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        self.tree.tag_configure("GOOD", background="#dff3e4")
        self.tree.tag_configure("MARGINAL", background="#fff2cc")
        self.tree.tag_configure("SEARCHING", background="#fce4d6")
        self.tree.tag_configure("IDLE", foreground="#777777")

        footer = ttk.Frame(self, padding=(14, 3, 14, 10))
        footer.pack(fill="x")

        ttk.Label(
            footer,
            text=(
                "GOOD: code and phase locked with C/N₀ ≥ 35 dB-Hz   |   "
                "MARGINAL: code locked with C/N₀ ≥ 25 dB-Hz   |   "
                "SEARCHING: not fully locked"
            ),
        ).pack(side="left")

        ttk.Label(
            footer,
            text=f"{APP_VERSION}  |  Command: {TRACKSTAT_COMMAND}",
        ).pack(side="right")

    def set_indicator(self, state: str) -> None:
        state = state.upper()
        colours = {
            "DISCONNECTED": ("#8a8a8a", "#666666"),
            "CONNECTING": ("#f4b942", "#b77f00"),
            "CONNECTED": ("#2ecc71", "#148f46"),
            "ERROR": ("#e74c3c", "#a93226"),
        }
        fill, outline = colours.get(state, colours["DISCONNECTED"])
        self.indicator.itemconfigure(
            self.indicator_circle, fill=fill, outline=outline
        )
        self.status_text_var.set(state)

    def refresh_ports(self) -> None:
        detected = sorted(
            {item.device for item in list_ports.comports()},
            key=lambda value: (
                len(value),
                value.upper(),
            ),
        )

        values = detected.copy()
        if DEFAULT_PORT not in values:
            values.append(DEFAULT_PORT)

        self.port_combo["values"] = values

        current = self.port_var.get().strip()
        if current:
            self.port_var.set(current)
        elif DEFAULT_PORT in values:
            self.port_var.set(DEFAULT_PORT)
        elif values:
            self.port_var.set(values[0])

    def connect_receiver(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            return

        port = self.port_var.get().strip()
        if not port:
            messagebox.showerror(APP_TITLE, "Select or enter a serial COM port.")
            return

        try:
            baudrate = int(self.baud_var.get())
        except ValueError:
            messagebox.showerror(APP_TITLE, "Select a valid serial baud rate.")
            return

        self.latest_message = None
        self.stop_event = threading.Event()
        self.worker = ReceiverWorker(
            port=port,
            baudrate=baudrate,
            event_queue=self.event_queue,
            stop_event=self.stop_event,
        )

        self.set_indicator("CONNECTING")
        self.connect_button.configure(state="disabled")
        self.disconnect_button.configure(state="normal")
        self.port_combo.configure(state="disabled")
        self.baud_combo.configure(state="disabled")
        self.solution_var.set("Solution: waiting")
        self.position_var.set("Position type: waiting")
        self.updated_var.set("Last update: --")
        self.summary_var.set("Waiting for TRACKSTAT data")

        self.worker.start()

    def disconnect_receiver(self) -> None:
        self.stop_event.set()
        self.disconnect_button.configure(state="disabled")
        self.set_indicator("DISCONNECTED")

    def process_events(self) -> None:
        try:
            while True:
                event_type, payload = self.event_queue.get_nowait()

                if event_type == "connected":
                    port, baudrate = payload
                    self.set_indicator("CONNECTED")
                    self.updated_var.set(
                        f"Connected: {port} at {baudrate:,} bit/s"
                    )

                elif event_type == "trackstat":
                    self.latest_message = payload
                    self.display_message(payload)

                elif event_type == "receiver_error":
                    self.updated_var.set(f"Receiver response: {payload}")

                elif event_type == "error":
                    self.set_indicator("ERROR")
                    self.connect_button.configure(state="normal")
                    self.disconnect_button.configure(state="disabled")
                    self.port_combo.configure(state="normal")
                    self.baud_combo.configure(state="readonly")
                    messagebox.showerror(
                        APP_TITLE,
                        "Serial communication failed:\n\n"
                        f"{payload}\n\n"
                        "Check COM14, the baud rate, the USB cable, and whether "
                        "another program already has the receiver port open.",
                    )

                elif event_type == "disconnected":
                    if self.status_text_var.get() != "ERROR":
                        self.set_indicator("DISCONNECTED")
                    self.connect_button.configure(state="normal")
                    self.disconnect_button.configure(state="disabled")
                    self.port_combo.configure(state="normal")
                    self.baud_combo.configure(state="readonly")
                    self.worker = None

        except queue.Empty:
            pass

        self.after(100, self.process_events)

    def display_message(self, message: TrackstatMessage) -> None:
        active = [obs for obs in message.observations if obs.is_active]
        unique_satellites = {obs.satellite_key for obs in active}
        locked_satellites = {
            obs.satellite_key for obs in active if obs.code_locked
        }

        counts: dict[str, int] = {}
        for system_id, prn in unique_satellites:
            name = SYSTEM_NAMES.get(system_id, f"System {system_id}")
            counts[name] = counts.get(name, 0) + 1

        ordered_names = (
            "GPS",
            "GLONASS",
            "Galileo",
            "BeiDou",
            "QZSS",
            "SBAS",
            "NavIC",
            "Other",
        )
        count_text = "  ".join(
            f"{name}: {counts[name]}" for name in ordered_names if counts.get(name)
        )

        self.solution_var.set(f"Solution: {message.solution_status}")
        self.position_var.set(f"Position type: {message.position_type}")
        self.updated_var.set(
            "Last update: "
            f"{message.received_at.strftime('%Y-%m-%d %H:%M:%S')}  |  "
            f"Cutoff: {message.cutoff_deg:.1f}°"
        )
        self.summary_var.set(
            f"{len(unique_satellites)} observed  |  "
            f"{len(locked_satellites)} code locked"
            + (f"\n{count_text}" if count_text else "")
        )

        self.refresh_table()

    def get_filtered_observations(self) -> list[Observation]:
        if self.latest_message is None:
            return []

        observations = list(self.latest_message.observations)

        if not self.show_idle_var.get():
            observations = [obs for obs in observations if obs.is_active]

        if self.primary_only_var.get():
            observations = [obs for obs in observations if obs.primary]

        constellation_filter = self.constellation_filter_var.get()
        if constellation_filter != "All":
            observations = [
                obs
                for obs in observations
                if obs.constellation == constellation_filter
            ]

        system_order = {
            "GPS": 0,
            "GLONASS": 1,
            "Galileo": 2,
            "BeiDou": 3,
            "QZSS": 4,
            "SBAS": 5,
            "NavIC": 6,
            "Other": 7,
        }

        observations.sort(
            key=lambda obs: (
                system_order.get(obs.constellation, 99),
                obs.prn,
                obs.signal_type,
                -obs.cno_dbhz,
            )
        )
        return observations

    def refresh_table(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)

        for obs in self.get_filtered_observations():
            prn_text = str(obs.prn)
            if obs.constellation == "GLONASS" and obs.glofreq:
                prn_text = f"{obs.prn} / F{obs.glofreq - 7:+d}"

            self.tree.insert(
                "",
                "end",
                values=(
                    obs.quality,
                    obs.constellation,
                    prn_text,
                    obs.signal,
                    f"{obs.cno_dbhz:.1f}",
                    f"{obs.locktime_s:.1f}",
                    f"{obs.doppler_hz:.1f}",
                    "YES" if obs.code_locked else "NO",
                    "YES" if obs.phase_locked else "NO",
                    obs.tracking_state_name,
                    obs.reject_status,
                    f"{obs.pseudorange_m:,.3f}",
                ),
                tags=(obs.quality,),
            )

    def export_csv(self) -> None:
        observations = self.get_filtered_observations()
        if not observations:
            messagebox.showinfo(APP_TITLE, "There is no displayed data to export.")
            return

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path_text = filedialog.asksaveasfilename(
            title="Export Current GNSS View",
            defaultextension=".csv",
            initialfile=f"PwrPak7_Satellites_{timestamp}.csv",
            filetypes=(("CSV files", "*.csv"), ("All files", "*.*")),
        )
        if not path_text:
            return

        path = Path(path_text)
        try:
            with path.open("w", newline="", encoding="utf-8-sig") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow(
                    (
                        "Status",
                        "Constellation",
                        "PRN",
                        "GLONASS Frequency",
                        "Signal",
                        "Signal Type",
                        "C/N0 dB-Hz",
                        "Lock Time s",
                        "Doppler Hz",
                        "Code Locked",
                        "Phase Locked",
                        "Parity Known",
                        "Tracking State",
                        "Observation Status",
                        "Pseudorange m",
                        "Pseudorange Residual m",
                        "Pseudorange Weight",
                        "Tracking Status Hex",
                        "Primary Signal",
                    )
                )

                for obs in observations:
                    writer.writerow(
                        (
                            obs.quality,
                            obs.constellation,
                            obs.prn,
                            obs.glofreq,
                            obs.signal,
                            obs.signal_type,
                            f"{obs.cno_dbhz:.3f}",
                            f"{obs.locktime_s:.3f}",
                            f"{obs.doppler_hz:.3f}",
                            obs.code_locked,
                            obs.phase_locked,
                            obs.parity_known,
                            obs.tracking_state_name,
                            obs.reject_status,
                            f"{obs.pseudorange_m:.3f}",
                            f"{obs.psr_residual_m:.3f}",
                            f"{obs.psr_weight:.3f}",
                            f"{obs.tracking_word:08x}",
                            obs.primary,
                        )
                    )

            messagebox.showinfo(
                APP_TITLE,
                f"Current GNSS view exported successfully:\n\n{path}",
            )
        except OSError as exc:
            messagebox.showerror(
                APP_TITLE,
                f"Could not export the CSV file:\n\n{exc}",
            )

    def on_close(self) -> None:
        self.stop_event.set()
        self.after(150, self.destroy)


def main() -> None:
    app = SatelliteMonitorApp()
    app.mainloop()


if __name__ == "__main__":
    main()
