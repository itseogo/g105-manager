"""MPRIS2 DBus media client for Spotify and Linux media players.

Uses GLib/Gio session DBus (pre-installed on Zorin OS / Ubuntu) with zero
extra external dependencies. Prefers Spotify (`org.mpris.MediaPlayer2.spotify`)
when running and automatically falls back to any active MPRIS2 media player
(Firefox, Chrome, Rhythmbox, VLC, etc.).

Tracks playback history locally so the previous track title is always
available on the G15/G510 LCD, and reads the upcoming track from
`org.mpris.MediaPlayer2.TrackList` whenever supported by the player
(or from forward history when stepping backward).
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .i18n import tr

logger = logging.getLogger(__name__)

_MPRIS_PREFIX = "org.mpris.MediaPlayer2."
_MPRIS_PATH = "/org/mpris/MediaPlayer2"
_IFACE_PLAYER = "org.mpris.MediaPlayer2.Player"
_IFACE_TRACKLIST = "org.mpris.MediaPlayer2.TrackList"
_IFACE_PROPS = "org.freedesktop.DBus.Properties"


@dataclass
class MediaState:
    """Current snapshot of the active MPRIS2 media player."""

    available: bool = False
    player_name: str = ""
    bus_name: str = ""
    status: str = "Stopped"  # "Playing", "Paused", "Stopped"
    title: str = ""
    artist: str = ""
    album: str = ""
    position_s: float = 0.0
    length_s: float = 0.0
    prev_title: str = ""
    next_title: str = ""


class MediaController:
    """Queries and controls Spotify / MPRIS2 media players over the session DBus."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._bus = None
        self._active_bus_name: str = ""
        self._current_track_key: str = ""
        self._current_display_title: str = ""
        self._prev_stack: List[str] = []
        self._next_stack: List[str] = []
        self._last_action: str = ""

    def _get_bus(self):
        if self._bus is not None:
            return self._bus
        try:
            from gi.repository import Gio

            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            return self._bus
        except Exception as exc:
            logger.debug("Session DBus unavailable: %s", exc)
            return None

    def _list_mpris_players(self) -> List[str]:
        bus = self._get_bus()
        if bus is None:
            return []
        try:
            from gi.repository import Gio

            res = bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "ListNames",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                500,
                None,
            )
            names = res.unpack()[0]
            return [n for n in names if n.startswith(_MPRIS_PREFIX)]
        except Exception as exc:
            logger.debug("ListNames failed: %s", exc)
            return []

    def _get_prop(self, bus_name: str, iface: str, prop: str):
        bus = self._get_bus()
        if bus is None:
            return None
        try:
            from gi.repository import Gio, GLib

            res = bus.call_sync(
                bus_name,
                _MPRIS_PATH,
                _IFACE_PROPS,
                "Get",
                GLib.Variant("(ss)", (iface, prop)),
                None,
                Gio.DBusCallFlags.NONE,
                400,
                None,
            )
            return res.unpack()[0]
        except Exception:
            return None

    def _call_player_method(self, bus_name: str, method: str, params=None) -> bool:
        bus = self._get_bus()
        if bus is None:
            return False
        try:
            from gi.repository import Gio

            bus.call_sync(
                bus_name,
                _MPRIS_PATH,
                _IFACE_PLAYER,
                method,
                params,
                None,
                Gio.DBusCallFlags.NONE,
                600,
                None,
            )
            return True
        except Exception as exc:
            logger.debug("MPRIS %s.%s failed: %s", bus_name, method, exc)
            return False

    def _select_player(self) -> Optional[str]:
        players = self._list_mpris_players()
        if not players:
            return None

        # 1. Strongly prefer Spotify if running
        for p in players:
            if "spotify" in p.lower():
                return p

        # 2. Otherwise prefer a currently Playing player
        for p in players:
            status = self._get_prop(p, _IFACE_PLAYER, "PlaybackStatus")
            if status == "Playing":
                return p

        # 3. Keep previously active player if still running
        if self._active_bus_name in players:
            return self._active_bus_name

        return players[0]

    @staticmethod
    def _friendly_player_name(bus_name: str) -> str:
        raw = bus_name.replace(_MPRIS_PREFIX, "")
        short = raw.split(".")[0]
        if "spotify" in raw.lower():
            return "SPOTIFY"
        return short.upper()[:10] or "MEDIA"

    def _try_tracklist_neighbors(
        self, bus_name: str, current_track_id: str
    ) -> Tuple[str, str]:
        """Try reading (prev_title, next_title) from MPRIS2 TrackList if supported."""
        if not current_track_id:
            return "", ""
        tracks = self._get_prop(bus_name, _IFACE_TRACKLIST, "Tracks")
        if not tracks or not isinstance(tracks, (list, tuple)):
            return "", ""
        try:
            idx = list(tracks).index(current_track_id)
        except ValueError:
            return "", ""

        prev_id = tracks[idx - 1] if idx > 0 else None
        next_id = tracks[idx + 1] if idx + 1 < len(tracks) else None
        want = [tid for tid in (prev_id, next_id) if tid]
        if not want:
            return "", ""

        bus = self._get_bus()
        if bus is None:
            return "", ""
        try:
            from gi.repository import Gio, GLib

            res = bus.call_sync(
                bus_name,
                _MPRIS_PATH,
                _IFACE_TRACKLIST,
                "GetTracksMetadata",
                GLib.Variant("(ao)", (want,)),
                None,
                Gio.DBusCallFlags.NONE,
                400,
                None,
            )
            metas = res.unpack()[0]
            by_id = {m.get("mpris:trackid", ""): m.get("xesam:title", "") for m in metas}
            return (
                str(by_id.get(prev_id, "")) if prev_id else "",
                str(by_id.get(next_id, "")) if next_id else "",
            )
        except Exception:
            return "", ""

    def _update_history(self, track_key: str, display_title: str) -> Tuple[str, str]:
        """Maintain local previous/next track stacks whenever the playing song changes."""
        with self._lock:
            if track_key and track_key != self._current_track_key:
                old_title = self._current_display_title
                if old_title:
                    if self._last_action == "previous":
                        self._next_stack.append(old_title)
                        if self._prev_stack and self._prev_stack[-1] == display_title:
                            self._prev_stack.pop()
                    elif self._last_action == "next":
                        self._prev_stack.append(old_title)
                        if self._next_stack and self._next_stack[-1] == display_title:
                            self._next_stack.pop()
                    else:
                        self._prev_stack.append(old_title)
                        self._next_stack.clear()
                    # Keep stacks bounded
                    self._prev_stack = self._prev_stack[-20:]
                    self._next_stack = self._next_stack[-20:]
                self._current_track_key = track_key
                self._current_display_title = display_title
                self._last_action = ""

            prev_t = self._prev_stack[-1] if self._prev_stack else ""
            next_t = self._next_stack[-1] if self._next_stack else ""
            return prev_t, next_t

    def poll(self) -> MediaState:
        """Query the active Spotify / MPRIS2 player and return a MediaState snapshot."""
        bus_name = self._select_player()
        if not bus_name:
            self._active_bus_name = ""
            return MediaState(available=False)

        self._active_bus_name = bus_name
        status = str(self._get_prop(bus_name, _IFACE_PLAYER, "PlaybackStatus") or "Stopped")
        meta = self._get_prop(bus_name, _IFACE_PLAYER, "Metadata") or {}
        pos_us = self._get_prop(bus_name, _IFACE_PLAYER, "Position") or 0

        title = str(meta.get("xesam:title", "") or "").strip()
        raw_artists = meta.get("xesam:artist", [])
        if isinstance(raw_artists, (list, tuple)):
            artist = ", ".join(str(a) for a in raw_artists if a)
        else:
            artist = str(raw_artists or "")
        album = str(meta.get("xesam:album", "") or "").strip()
        length_us = int(meta.get("mpris:length", 0) or 0)
        track_id = str(meta.get("mpris:trackid", "") or "")

        track_key = f"{bus_name}:{track_id or title}:{artist}"
        hist_prev, hist_next = self._update_history(track_key, title)

        # Prefer player's native TrackList neighbors if supported, else use local history
        tl_prev, tl_next = self._try_tracklist_neighbors(bus_name, track_id)
        prev_title = tl_prev or hist_prev
        next_title = tl_next or hist_next

        return MediaState(
            available=True,
            player_name=self._friendly_player_name(bus_name),
            bus_name=bus_name,
            status=status,
            title=title,
            artist=artist,
            album=album,
            position_s=max(0.0, float(pos_us) / 1_000_000.0),
            length_s=max(0.0, float(length_us) / 1_000_000.0),
            prev_title=prev_title,
            next_title=next_title,
        )

    def _target_bus(self) -> Optional[str]:
        return self._active_bus_name or self._select_player()

    def play_pause(self) -> Tuple[bool, str]:
        bus_name = self._target_bus()
        if not bus_name:
            return False, tr("Kein Spotify/Media-Player aktiv")
        ok = self._call_player_method(bus_name, "PlayPause")
        return ok, f"{self._friendly_player_name(bus_name)}: Play/Pause"

    def stop(self) -> Tuple[bool, str]:
        bus_name = self._target_bus()
        if not bus_name:
            return False, tr("Kein Spotify/Media-Player aktiv")
        # Spotify Linux sometimes ignores Stop(); fall back to Pause() so Stop always halts playback
        ok = self._call_player_method(bus_name, "Stop")
        if not ok or "spotify" in bus_name.lower():
            self._call_player_method(bus_name, "Pause")
            ok = True
        return ok, f"{self._friendly_player_name(bus_name)}: {tr('Stopp')}"

    def previous_track(self) -> Tuple[bool, str]:
        bus_name = self._target_bus()
        if not bus_name:
            return False, tr("Kein Spotify/Media-Player aktiv")
        with self._lock:
            self._last_action = "previous"
        ok = self._call_player_method(bus_name, "Previous")
        return ok, f"{self._friendly_player_name(bus_name)}: {tr('Vorheriger Titel')}"

    def next_track(self) -> Tuple[bool, str]:
        bus_name = self._target_bus()
        if not bus_name:
            return False, tr("Kein Spotify/Media-Player aktiv")
        with self._lock:
            self._last_action = "next"
        ok = self._call_player_method(bus_name, "Next")
        return ok, f"{self._friendly_player_name(bus_name)}: {tr('Nächster Titel')}"
