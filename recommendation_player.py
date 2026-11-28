"""Control one local YouTube player and confirm playback before advancing."""

import json
import re
import secrets
import subprocess
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


MAC_CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


def youtube_video_id(url):
    parts = urlsplit(url)
    videos = parse_qs(parts.query).get("v", [])
    if (parts.scheme != "https" or parts.netloc != "www.youtube.com" or parts.path != "/watch"
            or len(videos) != 1 or not re.fullmatch(r"[A-Za-z0-9_-]{11}", videos[0])):
        raise ValueError("선택된 후보에 올바른 유튜브 영상 링크가 없습니다.")
    return videos[0]


class RecommendationPlayer:
    def __init__(self):
        self._lock = threading.Lock()
        self._answered = threading.Event()
        self._command = None
        self._result = None
        self._sequence = 0
        self._page = Path(__file__).with_name("recommendation_player.html").read_bytes()
        self._path = f"/{secrets.token_urlsafe(24)}/"
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._origin = f"http://127.0.0.1:{self._server.server_port}"
        self._opened = False
        self._browser = None
        self._browser_profile = None
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()
        if self._browser is not None:
            self._browser.terminate()
            try:
                self._browser.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._browser.kill()
                self._browser.wait()
            self._browser_profile.cleanup()

    def _open_page(self):
        url = self._origin + self._path
        if MAC_CHROME.is_file():
            # Grant autoplay only to the browser instance opened for Home DJ.
            profile = tempfile.TemporaryDirectory(prefix="home-dj-chrome-")
            try:
                self._browser = subprocess.Popen(
                    [
                        str(MAC_CHROME),
                        f"--user-data-dir={profile.name}",
                        "--no-first-run",
                        "--no-default-browser-check",
                        "--autoplay-policy=no-user-gesture-required",
                        url,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except OSError:
                profile.cleanup()
            else:
                self._browser_profile = profile
                return True
        return webbrowser.open(url, new=2)

    def play(self, item):
        video_id = youtube_video_id(item["url"])
        with self._lock:
            self._sequence += 1
            self._result = None
            self._answered.clear()
            self._command = {
                "sequence": self._sequence,
                "video_id": video_id,
                "name": item.get("youtube_title") or item["name"],
            }
        if not self._opened:
            if not self._open_page():
                raise RuntimeError("Home DJ 재생 화면을 열 수 없습니다.")
            self._opened = True
        if not self._answered.wait(timeout=60):
            raise RuntimeError("60초 내 재생을 확인하지 못했습니다. Home DJ 재생 화면을 확인해 주세요.")
        with self._lock:
            result = self._result
        if result["status"] == "playing":
            return True
        if result["status"] == "restored":
            return False
        raise RuntimeError(f"재생을 확인하지 못했습니다. {result.get('error', '')}")

    def _accept_result(self, result):
        with self._lock:
            if (
                self._command is None or self._result is not None
                or result.get("sequence") != self._command["sequence"]
                or result.get("video_id") != self._command["video_id"]
                or result.get("status") not in ("playing", "restored", "failed")
            ):
                return
            self._result = result
            self._answered.set()

    def _handler(self):
        player = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def respond(self, status, body, content_type="application/json"):
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == player._path:
                    self.respond(200, player._page, "text/html; charset=utf-8")
                elif self.path == player._path + "command":
                    with player._lock:
                        body = json.dumps(player._command).encode()
                    self.respond(200, body)
                else:
                    self.respond(404, b"{}")

            def do_POST(self):
                if self.path != player._path + "result" or self.headers.get("Origin") != player._origin:
                    self.respond(404, b"{}")
                    return
                try:
                    size = int(self.headers.get("Content-Length", 0))
                    if not 0 < size <= 2048:
                        raise ValueError
                    result = json.loads(self.rfile.read(size))
                    if not isinstance(result, dict):
                        raise ValueError
                except (ValueError, UnicodeDecodeError):
                    self.respond(400, b"{}")
                    return
                player._accept_result(result)
                self.respond(200, b"{}")

        return Handler
