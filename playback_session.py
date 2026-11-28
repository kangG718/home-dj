"""Keep the Mac player and the Android controls in sync through Django."""

import time
from datetime import datetime, timedelta
from uuid import uuid4

from recommendation_publisher import PhotoServerHTTPError
from selection_context import SEOUL


CONTROL_POLL_SECONDS = 3
PREPARE_BEFORE_END_SECONDS = 90
SESSION_ENDPOINT = "/api_root/playback-session/"


class PlaybackSession:
    poll_interval_seconds = CONTROL_POLL_SECONDS

    def __init__(self, publisher, player):
        self.publisher = publisher
        self.player = player
        self.session_id = str(uuid4())
        self.playback = {}
        self._next_sync = 0
        self._registered = False
        self._unsupported = False
        self._connection_warning = False
        self._acknowledged_command_id = None
        self._active_recommendation_id = None
        self._prepared_sequence = None

    @property
    def needs_replacement(self):
        remaining = self.playback.get("seconds_remaining")
        return bool(self.playback.get("ended") or (
            self.playback.get("state") == "playing"
            and remaining is not None and remaining <= PREPARE_BEFORE_END_SECONDS
        ))

    @property
    def preparation_due(self):
        sequence = self.playback.get("sequence")
        return self.needs_replacement and sequence is not None and sequence != self._prepared_sequence

    def mark_checked(self):
        if self.needs_replacement:
            self._prepared_sequence = self.playback.get("sequence")

    def mark_playing(self, recommendation_id):
        self._active_recommendation_id = recommendation_id

    def _payload(self, item, deadline, awaiting_response):
        name = (item.get("youtube_title") or item["name"]) if item is not None else ""
        state = self.playback.get("state", "starting")
        if item is None and not self._registered:
            state = "starting"
        return {
            "session_id": self.session_id,
            "playlist_name": "" if state == "stopped" else name,
            "state": state,
            "next_check_at": None if deadline is None else (
                datetime.now(SEOUL) + timedelta(seconds=max(0, deadline - time.monotonic()))
            ).isoformat(),
            "awaiting_response": awaiting_response,
            "acknowledged_command_id": self._acknowledged_command_id,
        }

    def sync(self, item, deadline=None, *, awaiting_response=False, force=False):
        self.playback = self.player.telemetry()
        if self.playback.get("ended") and self._active_recommendation_id is not None:
            self.publisher.finish_playback(self._active_recommendation_id)
            self._active_recommendation_id = None
        if self._unsupported or (not force and time.monotonic() < self._next_sync):
            return False
        self._next_sync = time.monotonic() + CONTROL_POLL_SECONDS
        self.publisher.flush_playback_reports()
        payload = self._payload(item, deadline, awaiting_response)
        if not self._registered:
            payload["start"] = True
        try:
            remote = self.publisher.request("PUT", SESSION_ENDPOINT, json=payload)
        except PhotoServerHTTPError as error:
            if error.status_code == 409:
                raise RuntimeError("이 계정으로 다른 Home DJ 재생이 시작되었습니다.") from error
            if error.status_code == 404 and not self._registered:
                self._unsupported = True
                print("이 서버에서는 Home DJ 원격 재생 제어를 사용할 수 없습니다.", flush=True)
                return False
            self._warn_connection()
            return False
        except (OSError, ValueError):
            self._warn_connection()
            return False
        self._registered = True
        self._connection_warning = False
        command = remote.get("command")
        command_id = remote.get("command_id")
        if command_id is None or command_id == self._acknowledged_command_id:
            return False
        self._acknowledged_command_id = command_id
        if command in ("pause", "resume"):
            if self.player.set_paused(command == "pause"):
                print("앱 요청 | 음악 일시정지" if command == "pause" else "앱 요청 | 음악 재개", flush=True)
            else:
                print("앱 요청 | 재생 상태 변경을 확인하지 못했습니다.", flush=True)
        return command == "check_now" and not awaiting_response

    def _warn_connection(self):
        if not self._connection_warning:
            print("서버에 현재 재생 상태를 보내지 못했습니다. 연결되면 다시 보냅니다.", flush=True)
            self._connection_warning = True

    def stop(self):
        if not self._registered:
            return
        self.playback = {"state": "stopped"}
        try:
            self.publisher.request("PUT", SESSION_ENDPOINT, json=self._payload(None, None, False))
        except (OSError, ValueError):
            pass
