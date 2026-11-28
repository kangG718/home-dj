"""Send a photographed change proposal to the photo blog service."""

import os
import time
from datetime import timedelta
from urllib.parse import urlsplit

import requests

from selection_context import season_for


POLL_INTERVAL_SECONDS = 2


class PhotoServerHTTPError(OSError):
    def __init__(self, path, status_code):
        super().__init__(f"사진 서버 요청을 처리하지 못했습니다 ({path}, HTTP {status_code}).")
        self.status_code = status_code


class RecommendationPublisher:
    def __init__(self, host, username, password):
        parts = urlsplit(host)
        local_http = parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1")
        if (
            not parts.hostname or (parts.scheme != "https" and not local_http)
            or parts.username is not None or parts.path not in ("", "/") or parts.query or parts.fragment
        ):
            raise ValueError("사진 서버 주소에 HTTPS 또는 로컬 HTTP 주소를 지정해 주세요.")
        self.host = host.rstrip("/")
        self.session = requests.Session()
        self._playback_reports = {}
        self._playback_ends = {}
        if local_http:
            self.session.trust_env = False
        try:
            response = self.request("POST", "/api-token-auth/", data={"username": username, "password": password})
            token = response["token"]
            if not isinstance(token, str) or not token:
                raise ValueError("사진 서버의 인증 응답이 올바르지 않습니다.")
            self.session.headers.update({"Authorization": f"Token {token}"})
        except (OSError, ValueError, KeyError):
            self.close()
            raise

    @classmethod
    def from_environment(cls):
        username = os.environ.get("PHOTO_BLOG_USERNAME")
        password = os.environ.get("PHOTO_BLOG_PASSWORD")
        if not username or not password:
            raise ValueError("사진 서버 로그인 환경변수 PHOTO_BLOG_USERNAME/PASSWORD를 설정해 주세요.")
        return cls(os.environ.get("PHOTO_BLOG_HOST", "http://127.0.0.1:8000"), username, password)

    def close(self):
        self.session.close()

    def request(self, method, path, **kwargs):
        response = self.session.request(method, self.host + path, timeout=10, allow_redirects=False, **kwargs)
        if not 200 <= response.status_code < 300:
            raise PhotoServerHTTPError(path, response.status_code)
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("사진 서버 응답의 형식이 올바르지 않습니다.")
        return data

    def pending(self):
        pending = self.request("GET", "/api_root/recommendations/", params={"status": "pending"})["results"]
        return pending[0] if pending else None

    def notify(self, recommendation_id):
        if not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
            return
        path = "/api_root/push-device/"
        try:
            token = self.request("GET", path)["token"]
            if not token:
                print("추천 알림 | 등록된 휴대폰이 없습니다.", flush=True)
                return
            import firebase_admin
            from firebase_admin import messaging

            try:
                app = firebase_admin.get_app()
            except ValueError:
                app = firebase_admin.initialize_app()
            parsed = urlsplit(self.host)
            scope = "local" if parsed.hostname in ("localhost", "127.0.0.1", "::1") else self.host
            message = messaging.Message(
                token=token,
                notification=messaging.Notification(
                    title="새 추천이 도착했어요", body="Home DJ에서 음악을 바꿀지 선택해 주세요.",
                ),
                data={"recommendation_id": str(recommendation_id), "recommendation_scope": scope},
                android=messaging.AndroidConfig(
                    priority="high", ttl=timedelta(minutes=5),
                    notification=messaging.AndroidNotification(
                        channel_id="home_dj_recommendations",
                        tag=f"home-dj-{scope}-{recommendation_id}",
                    ),
                ),
            )
            try:
                messaging.send(message, app=app)
            except messaging.UnregisteredError:
                self.request("DELETE", path, json={"token": token})
                print("추천 알림 | 휴대폰에서 Home DJ를 다시 열어 연결해 주세요.", flush=True)
            else:
                print(f"추천 알림 전송 | 추천 {recommendation_id}번", flush=True)
        except Exception:
            # An unavailable push service doesn't change Django's pending recommendation.
            print("추천 알림을 보내지 못했습니다. 앱에서 대기 중인 추천을 확인해 주세요.", flush=True)

    def wait_for_decision(self, recommendation_id, *, heartbeat=None):
        if type(recommendation_id) is not int or recommendation_id <= 0:
            raise ValueError("추천 번호가 올바르지 않습니다.")
        path = f"/api_root/recommendations/{recommendation_id}/"
        while True:
            if heartbeat is not None:
                heartbeat()
            try:
                recommendation = self.request("GET", path)
            except PhotoServerHTTPError as error:
                if error.status_code in (404, 410):
                    return "closed"
                if error.status_code < 500 and error.status_code != 429:
                    raise
            except (requests.ConnectionError, requests.Timeout):
                pass
            else:
                if recommendation["id"] != recommendation_id:
                    raise ValueError("요청한 추천 번호와 받은 추천 번호가 다릅니다.")
                status = recommendation["status"]
                if status in ("approved", "rejected", "closed"):
                    return status
                if status != "pending":
                    raise ValueError("알 수 없는 추천 상태입니다.")
            time.sleep(POLL_INTERVAL_SECONDS)

    def report_playback(self, recommendation_id, result, error=""):
        self._playback_reports[recommendation_id] = {"result": result, "error": error[:500]}
        self.flush_playback_reports()

    def finish_playback(self, recommendation_id):
        self._playback_ends[recommendation_id] = None
        self.flush_playback_reports()

    def flush_playback_reports(self):
        for recommendation_id, payload in list(self._playback_reports.items()):
            path = f"/api_root/recommendations/{recommendation_id}/playback-result/"
            label = "재생 시작" if payload["result"] == "playing" else "재생 실패"
            if not self._send_playback_update(path, recommendation_id, label, payload):
                return
            del self._playback_reports[recommendation_id]
        for recommendation_id in list(self._playback_ends):
            path = f"/api_root/recommendations/{recommendation_id}/finish-playback/"
            if not self._send_playback_update(path, recommendation_id, "재생 종료", {}):
                return
            del self._playback_ends[recommendation_id]

    def _send_playback_update(self, path, recommendation_id, label, payload):
        try:
            self.request("POST", path, json=payload)
        except PhotoServerHTTPError as error:
            if error.status_code < 500 and error.status_code != 429:
                print(f"재생 결과 저장 실패 | 추천 {recommendation_id}번 | HTTP {error.status_code}", flush=True)
                return True
        except (requests.RequestException, ValueError):
            pass
        else:
            print(f"서버에 재생 결과 저장 | 추천 {recommendation_id}번 | {label}", flush=True)
            return True
        print(f"재생 결과 전송 대기 | 추천 {recommendation_id}번 | 다음 연결 때 재시도", flush=True)
        return False

    def publish(self, photo, objects, context, current, suggested, reason, *, captured_at=None):
        pending = self.pending()
        if pending is not None:
            return pending, False

        captured_at = captured_at if captured_at is not None else context.moment
        with photo.open("rb") as image:
            post = self.request(
                "POST", "/api_root/Post/",
                data={"title": "Home DJ 2613", "text": f"검출 객체: {', '.join(objects) or '없음'}"},
                files={"image": ("home-dj.jpg", image, "image/jpeg")},
            )
        data = {
            "post": post["id"],
            "current_playlist_id": current["id"],
            "current_playlist_name": current.get("youtube_title") or current["name"],
            "suggested_playlist_id": suggested["id"],
            "suggested_playlist_name": suggested.get("youtube_title") or suggested["name"],
            "suggested_playlist_url": suggested["url"],
            "reason": reason,
            "scene": {
                "captured_at": captured_at.isoformat(),
                "objects": list(objects),
                "period": context.period,
                "season": season_for(context.moment),
                "weather_category": context.weather_category,
                "weather": context.weather,
            },
        }
        try:
            try:
                result = self.request("POST", "/api_root/recommendations/", json=data)
            except (requests.ConnectionError, requests.Timeout):
                # A retry for this photo uses the same recommendation on the server.
                result = self.request("POST", "/api_root/recommendations/", json=data)
        except (OSError, ValueError) as error:
            raise OSError(f"사진 {data['post']}번을 게시했으나 추천 등록을 확인하지 못했습니다. {error}") from error
        return result, True
