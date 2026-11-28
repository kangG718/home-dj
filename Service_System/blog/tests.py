"""Automated checks for the photo blog REST API."""

from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test.utils import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import PlaylistRecommendation, Post


class PostAPITests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="api_tester")
        self.client = APIClient()
        self.post_url = reverse("post-list")
        self.post = Post.objects.create(
            author=self.user,
            title="첫 번째 사진",
            text="사진 설명",
            published_date=timezone.now(),
        )

    def test_get_post_list_returns_json_array(self):
        response = self.client.get(self.post_url, HTTP_ACCEPT="application/json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertIsInstance(response.data, list)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["author"], self.user.pk)
        self.assertEqual(response.data[0]["title"], self.post.title)
        self.assertEqual(response.data[0]["text"], self.post.text)
        self.assertIn("image", response.data[0])

    def test_get_post_detail_returns_requested_post(self):
        detail_url = reverse("post-detail", args=[self.post.pk])
        response = self.client.get(detail_url, HTTP_ACCEPT="application/json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["title"], self.post.title)

    def test_anonymous_user_cannot_create_post(self):
        post_data = {"author": self.user.pk, "title": "차단 대상", "text": "설명"}
        response = self.client.post(self.post_url, post_data, format="json")

        self.assertIn(response.status_code, (401, 403))
        self.assertEqual(Post.objects.count(), 1)

    def test_authenticated_user_can_upload_post_with_image(self):
        self.client.force_authenticate(user=self.user)
        image_bytes = BytesIO()
        Image.new("RGB", (2, 2), "red").save(image_bytes, format="PNG")
        uploaded_image = SimpleUploadedFile(
            "test.png", image_bytes.getvalue(), content_type="image/png"
        )

        with TemporaryDirectory() as media_dir, override_settings(MEDIA_ROOT=media_dir):
            post_data = {
                "author": self.user.pk,
                "title": "새 사진",
                "text": "새 설명",
                "image": uploaded_image,
            }
            response = self.client.post(
                self.post_url, post_data, format="multipart"
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(Post.objects.count(), 2)
        created_post = Post.objects.get(title="새 사진")
        self.assertEqual(created_post.author, self.user)
        self.assertEqual(created_post.text, "새 설명")
        self.assertTrue(created_post.image.name.endswith("test.png"))
        self.assertEqual(response.data["id"], created_post.pk)

    def test_photo_reads_are_public_and_rest_changes_require_ownership(self):
        url = reverse("post-detail", args=[self.post.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        other = get_user_model().objects.create_user(username="photo_reader")
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.patch(url, {"title": "다른 작성자"}).status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.client.force_authenticate(self.user)
        response = self.client.patch(url, {"title": "사진 수정"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["title"], "사진 수정")

    def test_browser_writes_require_login_and_edit_requires_ownership(self):
        new = reverse("post_new")
        edit = reverse("post_edit", args=[self.post.pk])
        detail = reverse("post_detail", args=[self.post.pk])
        for url in (new, edit):
            self.assertEqual(self.client.get(url).status_code, 302)
        other = get_user_model().objects.create_user(username="web_reader")
        self.client.force_login(other)
        self.assertEqual(self.client.get(edit).status_code, 404)
        self.assertNotContains(self.client.get(detail), edit)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(new).status_code, 200)
        self.assertEqual(self.client.get(edit).status_code, 200)
        self.assertContains(self.client.get(detail), edit)


class PlaylistRecommendationAPITests(TestCase):
    client_class = APIClient

    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(username="recommendation_tester")
        self.other_user = user_model.objects.create_user(username="other_tester")
        self.post = Post.objects.create(author=self.user, title="공부 장면", text="책과 휴대폰")
        self.endpoint = reverse("playlist-recommendation-list")
        self.data = {
            "post": self.post.pk,
            "current_playlist_id": 12,
            "current_playlist_name": "하루 끝 피아노와 바이올린",
            "suggested_playlist_id": 3,
            "suggested_playlist_name": "집중 로파이",
            "reason": "책과 휴대폰이 함께 보입니다.",
        }
        self.use_token(self.user)

    def use_token(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")

    def test_push_device_token_is_visible_only_to_its_account(self):
        url = reverse("recommendation-push-device")
        token = "test-device:token"
        response = self.client.put(url, {"token": token}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get(url).data, {"token": token})
        self.use_token(self.other_user)
        self.assertEqual(self.client.get(url).data, {"token": None})
        self.client.delete(url, {"token": token}, format="json")
        self.client.credentials()
        self.assertEqual(self.client.get(url).status_code, 401)
        self.use_token(self.user)
        self.assertEqual(self.client.get(url).data, {"token": token})

    def test_stale_push_device_cleanup_preserves_a_newer_token(self):
        url = reverse("recommendation-push-device")
        self.client.put(url, {"token": "old-device"}, format="json")
        self.client.put(url, {"token": "new-device"}, format="json")
        self.client.delete(url, {"token": "old-device"}, format="json")
        self.assertEqual(self.client.get(url).data, {"token": "new-device"})

    def test_creates_pending_recommendation_for_owned_photo(self):
        response = self.client.post(self.endpoint, {**self.data, "status": "approved"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(response.data["post"], self.post.pk)
        self.assertEqual(response.data["suggested_playlist_id"], 3)
        self.assertEqual(response.data["suggested_playlist_url"], "")
        self.assertIsNone(response.data["scene"])
        record = PlaylistRecommendation.objects.get()
        self.assertEqual(record.author, self.user)
        self.assertEqual(record.post, self.post)

    def test_playlist_links_are_optional_and_limited_to_youtube_media(self):
        for url in (
            "http://www.youtube.com/watch?v=qLmYtSG2TUA",
            "https://www.youtube.com.example.org/watch?v=qLmYtSG2TUA",
            "https://reader@www.youtube.com/watch?v=qLmYtSG2TUA",
            "https://www.youtube.com/redirect?q=https://example.org",
            "https://www.youtube.com/watch?v=too-short",
        ):
            with self.subTest(url=url):
                response = self.client.post(self.endpoint, {**self.data, "suggested_playlist_url": url}, format="json")
                self.assertEqual(response.status_code, 400, response.data)

        for url in (
            "https://www.youtube.com/watch?v=qLmYtSG2TUA",
            "https://www.youtube.com/playlist?list=PLqLmYtSG2TUA",
            "https://m.youtube.com/shorts/qLmYtSG2TUA",
            "https://youtu.be/qLmYtSG2TUA?si=example",
        ):
            with self.subTest(url=url):
                photo = Post.objects.create(author=self.user, title="링크 확인", text="")
                data = {**self.data, "post": photo.pk, "suggested_playlist_url": url}
                response = self.client.post(self.endpoint, data, format="json")
                self.assertEqual(response.status_code, 201, response.data)
                decision = reverse("playlist-recommendation-decision", args=[response.data["id"]])
                self.client.post(decision, {"decision": "keep"}, format="json")
                self.assertEqual(response.data["suggested_playlist_url"], url)

    def test_replaying_same_photo_and_proposal_returns_same_record(self):
        first = self.client.post(self.endpoint, self.data, format="json")
        again = self.client.post(self.endpoint, self.data, format="json")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(again.status_code, 200, again.data)
        self.assertEqual(first.data, again.data)
        self.assertEqual(PlaylistRecommendation.objects.count(), 1)
        changed = self.client.post(self.endpoint, {**self.data, "reason": "다른 이유"}, format="json")
        self.assertEqual(changed.status_code, 409)

    def test_only_one_pending_recommendation_per_user(self):
        self.assertEqual(self.client.post(self.endpoint, self.data, format="json").status_code, 201)
        second_photo = Post.objects.create(author=self.user, title="다른 사진", text="")
        second = self.client.post(self.endpoint, {**self.data, "post": second_photo.pk}, format="json")
        self.assertEqual(second.status_code, 409, second.data)
        self.use_token(self.other_user)
        other_photo = Post.objects.create(author=self.other_user, title="다른 사용자의 사진", text="")
        other = self.client.post(self.endpoint, {**self.data, "post": other_photo.pk}, format="json")
        self.assertEqual(other.status_code, 201, other.data)
        self.assertEqual(PlaylistRecommendation.objects.count(), 2)

    def test_does_not_propose_the_current_track(self):
        data = {**self.data, "suggested_playlist_id": self.data["current_playlist_id"]}
        self.assertEqual(self.client.post(self.endpoint, data, format="json").status_code, 400)
        self.assertFalse(PlaylistRecommendation.objects.exists())

    def test_recommendation_is_visible_only_to_photo_owner(self):
        first = self.client.post(self.endpoint, self.data, format="json")
        detail = reverse("playlist-recommendation-detail", args=[first.data["id"]])
        self.assertEqual(self.client.get(detail).status_code, 200)
        self.use_token(self.other_user)
        self.assertEqual(self.client.get(self.endpoint).data["count"], 0)
        self.assertEqual(self.client.get(detail).status_code, 404)
        denied = self.client.post(self.endpoint, self.data, format="json")
        self.assertEqual(denied.status_code, 400, denied.data)
        self.assertEqual(PlaylistRecommendation.objects.count(), 1)

    def test_requires_authentication_for_read_and_create(self):
        self.client.credentials()
        self.assertEqual(self.client.get(self.endpoint).status_code, 401)
        self.assertEqual(self.client.post(self.endpoint, self.data, format="json").status_code, 401)

    def test_rejected_feedback_only_returns_three_recent_matching_opinions(self):
        url = reverse("playlist-recommendation-rejected-feedback")
        now = timezone.now()
        defaults = {key: value for key, value in self.data.items() if key != "post"}
        scene = {
            "captured_at": "2026-11-26T21:41:00+09:00",
            "objects": ["book", "cell phone"],
            "period": "저녁",
            "season": "가을",
            "weather_category": "화창",
            "weather": "맑음",
        }

        def create_history(author=None, **changes):
            author = self.user if author is None else author
            photo = Post.objects.create(author=author, title="이전 촬영 장면", text="")
            return PlaylistRecommendation.objects.create(author=author, post=photo, **{
                **defaults,
                "status": "rejected",
                "feedback": "예전에 남긴 이유",
                "responded_at": now,
                "scene": scene,
                **changes,
            })

        latest = create_history(feedback="공부할 때는 피아노를 더 선호해요.")
        third = create_history(responded_at=now - timedelta(days=2))
        create_history(responded_at=now - timedelta(days=4))
        second = create_history(responded_at=now - timedelta(days=1))
        create_history(responded_at=None)
        create_history(feedback="   ")
        create_history(status="approved")
        create_history(suggested_playlist_id=5)
        create_history(author=self.other_user, feedback="다른 계정의 의견")

        response = self.client.get(url, {"playlist_id": 3, "author": self.other_user.pk})
        self.assertEqual(response.status_code, 200)
        results = response.data["results"]
        self.assertEqual([record["id"] for record in results], [latest.pk, second.pk, third.pk])
        self.assertEqual(results[0]["feedback"], latest.feedback)
        self.assertEqual(results[0]["scene"], scene)

    def test_rejected_feedback_validates_requested_playlist_and_requires_login(self):
        url = reverse("playlist-recommendation-rejected-feedback")
        for query in ({}, {"playlist_id": "music"}, {"playlist_id": 0}, {"playlist_id": 2**31}):
            with self.subTest(query=query):
                self.assertEqual(self.client.get(url, query).status_code, 400)
        self.assertEqual(self.client.get(url, {"playlist_id": 3}).data, {"results": []})
        self.client.credentials()
        self.assertEqual(self.client.get(url, {"playlist_id": 3}).status_code, 401)

    def new_decision_url(self, **extra):
        created = self.client.post(self.endpoint, {**self.data, **extra}, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        return reverse("playlist-recommendation-decision", args=[created.data["id"]])

    def new_playback_candidate(self, author):
        self.use_token(author)
        photo = Post.objects.create(author=author, title="재생 시험 장면", text="")
        response = self.client.post(self.endpoint, {**self.data, "post": photo.pk}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(response.data["playback_result"])
        self.assertIsNone(response.data["playback_reported_at"])
        return response.data["id"]

    def report_playback(self, recommendation_id, **data):
        url = reverse("playlist-recommendation-playback-result", args=[recommendation_id])
        return self.client.post(url, data, format="json")

    def test_only_confirmed_playback_replaces_previous_active_recommendation(self):
        approve = {"decision": "approve"}
        original = self.new_playback_candidate(self.user)
        original_decision = reverse("playlist-recommendation-decision", args=[original])
        self.client.post(original_decision, approve, format="json")
        first = self.report_playback(original, result="playing")
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.data["playback_result"], "playing")
        self.assertIsNotNone(first.data["playback_reported_at"])

        unrelated = self.new_playback_candidate(self.other_user)
        other_decision = reverse("playlist-recommendation-decision", args=[unrelated])
        self.client.post(other_decision, approve, format="json")
        self.assertEqual(self.report_playback(unrelated, result="playing").status_code, 200)

        upcoming = self.new_playback_candidate(self.user)
        new_decision = reverse("playlist-recommendation-decision", args=[upcoming])
        approval = self.client.post(new_decision, approve, format="json")
        self.assertIsNone(approval.data["playback_result"])
        self.assertEqual(PlaylistRecommendation.objects.get(pk=original).status, "approved")
        report = self.report_playback(upcoming, result="playing")
        self.assertEqual(report.status_code, 200, report.data)
        self.assertEqual(report.data["status"], "approved")
        self.assertEqual(PlaylistRecommendation.objects.get(pk=original).status, "closed")
        self.assertEqual(PlaylistRecommendation.objects.get(pk=original).closed_reason, "replaced")
        self.assertEqual(PlaylistRecommendation.objects.get(pk=unrelated).status, "approved")

        retry = self.report_playback(original, result="playing")
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.data["status"], "closed")
        self.assertEqual(retry.data["playback_reported_at"], first.data["playback_reported_at"])
        decision_retry = self.client.post(original_decision, approve, format="json")
        self.assertEqual(decision_retry.status_code, 200)
        self.assertEqual(decision_retry.data["status"], "closed")
        self.assertEqual(self.report_playback(original, result="failed").status_code, 409)

    def test_failed_playback_remains_approved_and_preserves_previous_active_recommendation(self):
        original = self.new_playback_candidate(self.user)
        original_decision = reverse("playlist-recommendation-decision", args=[original])
        self.client.post(original_decision, {"decision": "approve"}, format="json")
        self.assertEqual(self.report_playback(original, result="playing").status_code, 200)

        upcoming = self.new_playback_candidate(self.user)
        new_decision = reverse("playlist-recommendation-decision", args=[upcoming])
        self.client.post(new_decision, {"decision": "approve"}, format="json")
        result = {"result": "failed", "error": "재생 상태 확인 시간 초과"}
        response = self.report_playback(upcoming, **result)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], "approved")
        self.assertEqual(response.data["playback_result"], "failed")
        self.assertEqual(response.data["playback_error"], result["error"])
        self.assertEqual(PlaylistRecommendation.objects.get(pk=original).status, "approved")
        self.assertEqual(self.report_playback(upcoming, **result).data, response.data)
        self.assertEqual(self.report_playback(upcoming, result="playing").status_code, 409)

    def test_stale_unreported_success_cannot_replace_a_newer_playing_recommendation(self):
        older = self.new_playback_candidate(self.user)
        older_decision = reverse("playlist-recommendation-decision", args=[older])
        self.client.post(older_decision, {"decision": "approve"}, format="json")
        newer = self.new_playback_candidate(self.user)
        newer_decision = reverse("playlist-recommendation-decision", args=[newer])
        self.client.post(newer_decision, {"decision": "approve"}, format="json")
        self.assertEqual(self.report_playback(newer, result="playing").status_code, 200)
        self.assertEqual(self.report_playback(older, result="playing").status_code, 409)
        stale = PlaylistRecommendation.objects.get(pk=older)
        self.assertEqual(stale.status, "approved")
        self.assertIsNone(stale.playback_result)
        self.assertIsNone(stale.playback_reported_at)
        self.assertEqual(PlaylistRecommendation.objects.get(pk=newer).status, "approved")

    def test_playback_report_requires_ownership_and_approval(self):
        candidate = self.new_playback_candidate(self.user)
        self.assertEqual(self.report_playback(candidate, result="playing").status_code, 409)
        self.assertEqual(self.report_playback(candidate, result="playing", error="오류").status_code, 400)
        decision = reverse("playlist-recommendation-decision", args=[candidate])
        self.client.post(decision, {"decision": "keep"}, format="json")
        self.assertEqual(self.report_playback(candidate, result="failed").status_code, 409)
        self.use_token(self.other_user)
        self.assertEqual(self.report_playback(candidate, result="playing").status_code, 404)
        self.client.credentials()
        self.assertEqual(self.report_playback(candidate, result="playing").status_code, 401)

    def test_natural_finish_only_closes_already_playing_recommendations(self):
        candidate = self.new_playback_candidate(self.user)
        url = reverse("playlist-recommendation-finish-playback", args=[candidate])
        self.assertEqual(self.client.post(url).status_code, 409)
        decision = reverse("playlist-recommendation-decision", args=[candidate])
        self.client.post(decision, {"decision": "approve"}, format="json")
        self.assertEqual(self.client.post(url).status_code, 409)
        self.assertEqual(self.report_playback(candidate, result="playing").status_code, 200)
        self.use_token(self.other_user)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.use_token(self.user)
        finished = self.client.post(url)
        self.assertEqual(finished.status_code, 200, finished.data)
        self.assertEqual(finished.data["status"], "closed")
        self.assertEqual(finished.data["closed_reason"], "ended")
        self.assertEqual(self.client.post(url).data, finished.data)

    def test_expired_recommendation_rejects_late_approval_and_releases_pending_slot(self):
        url = self.new_decision_url()
        record = PlaylistRecommendation.objects.get()
        old = timezone.now() - timedelta(minutes=6)
        PlaylistRecommendation.objects.filter(pk=record.pk).update(created_at=old)
        response = self.client.post(url, {"decision": "approve"}, format="json")
        self.assertEqual(response.status_code, 409)
        detail = reverse("playlist-recommendation-detail", args=[record.pk])
        self.assertEqual(self.client.get(detail).data["status"], "closed")
        self.assertEqual(self.client.get(detail).data["closed_reason"], "expired")
        self.assertEqual(self.client.get(self.endpoint, {"status": "pending"}).data["count"], 0)
        second = Post.objects.create(author=self.user, title="다음 사진", text="")
        next_rec = self.client.post(self.endpoint, {**self.data, "post": second.pk}, format="json")
        self.assertEqual(next_rec.status_code, 201, next_rec.data)

    def test_approve_saves_response_and_releases_pending_slot(self):
        url = self.new_decision_url()
        self.assertEqual(self.client.get(self.endpoint, {"status": "pending"}).data["count"], 1)
        response = self.client.post(url, {"decision": "approve"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], "approved")
        self.assertEqual(response.data["feedback"], "")
        self.assertIsNotNone(response.data["responded_at"])
        self.assertEqual(self.client.get(self.endpoint, {"status": "pending"}).data["count"], 0)
        self.assertEqual(self.client.get(self.endpoint).data["count"], 1)
        second = Post.objects.create(author=self.user, title="다음 장면", text="")
        next_rec = self.client.post(self.endpoint, {**self.data, "post": second.pk}, format="json")
        self.assertEqual(next_rec.status_code, 201, next_rec.data)

    def test_keep_saves_optional_opinion_with_the_original_scene(self):
        scene = {
            "captured_at": "2026-11-26T21:41:00+09:00",
            "objects": ["book", "cell phone", "person"],
            "period": "저녁",
            "season": "가을",
            "weather_category": "화창",
            "weather": "맑음, 7.9°C",
        }
        url = self.new_decision_url(scene=scene)
        feedback = "공부할 땐 비트보다 조용한 피아노를 선호해요."
        response = self.client.post(url, {"decision": "keep", "feedback": feedback}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], "rejected")
        record = PlaylistRecommendation.objects.get()
        self.assertEqual(record.post_id, self.post.pk)
        self.assertEqual(record.current_playlist_id, 12)
        self.assertEqual(record.suggested_playlist_id, 3)
        self.assertEqual(record.feedback, feedback)
        self.assertEqual(record.scene, scene)
        history = self.client.get(self.endpoint).data["results"][0]
        self.assertEqual(history["feedback"], feedback)
        self.assertEqual(history["scene"], scene)

    def test_scene_validates_labels_and_normalizes_retried_object_order(self):
        scene = {
            "captured_at": "2026-11-26T12:41:00Z",
            "objects": ["person", "book", "book"],
            "period": "저녁",
            "season": "가을",
            "weather_category": None,
        }
        invalid = self.client.post(self.endpoint, {**self.data, "scene": {**scene, "period": "밤"}}, format="json")
        self.assertEqual(invalid.status_code, 400)
        self.assertFalse(PlaylistRecommendation.objects.exists())
        first = self.client.post(self.endpoint, {**self.data, "scene": scene}, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        second = self.client.post(
            self.endpoint, {**self.data, "scene": {**scene, "objects": ["book", "person"]}}, format="json",
        )
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(first.data, second.data)
        self.assertEqual(first.data["scene"]["captured_at"], "2026-11-26T21:41:00+09:00")
        self.assertEqual(first.data["scene"]["objects"], ["book", "person"])

    def test_keep_accepts_an_omitted_opinion_and_rejects_an_overlong_opinion(self):
        url = self.new_decision_url()
        invalid = self.client.post(url, {"decision": "keep", "feedback": "가" * 501}, format="json")
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(PlaylistRecommendation.objects.get().status, "pending")
        response = self.client.post(url, {"decision": "keep"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], "rejected")
        self.assertEqual(response.data["feedback"], "")

    def test_repeated_response_keeps_first_opinion_and_timestamp(self):
        url = self.new_decision_url()
        data = {"decision": "keep", "feedback": "지금 곡이 더 편안해요."}
        first = self.client.post(url, data, format="json")
        self.assertEqual(first.status_code, 200, first.data)
        retry = self.client.post(url, data, format="json")
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(first.data, retry.data)
        for other in ({"decision": "approve"}, {**data, "feedback": "나중에 제출된 의견"}):
            with self.subTest(other=other):
                self.assertEqual(self.client.post(url, other, format="json").status_code, 409)
        detail = reverse("playlist-recommendation-detail", args=[first.data["id"]])
        self.assertEqual(self.client.get(detail).data, first.data)

    def test_only_the_owner_can_answer_the_recommendation(self):
        url = self.new_decision_url()
        self.use_token(self.other_user)
        self.assertEqual(self.client.post(url, {"decision": "approve"}, format="json").status_code, 404)
        self.client.credentials()
        self.assertEqual(self.client.post(url, {"decision": "approve"}, format="json").status_code, 401)
        self.assertEqual(PlaylistRecommendation.objects.get().status, "pending")


class PlaybackSessionAPITests(TestCase):
    client_class = APIClient

    def setUp(self):
        users = get_user_model()
        self.user = users.objects.create_user(username="session_tester")
        self.other_user = users.objects.create_user(username="session_reader")
        self.url = reverse("playback-session")
        self.session_id = str(uuid4())
        self.data = {
            "session_id": self.session_id,
            "playlist_name": "겨울 저녁 재즈",
            "state": "playing",
            "next_check_at": (timezone.now() + timedelta(seconds=30)).isoformat(),
            "awaiting_response": False,
        }
        self.client.force_authenticate(self.user)

    def update(self, **changes):
        return self.client.put(self.url, {**self.data, **changes}, format="json")

    def command(self, command, **changes):
        return self.client.post(self.url, {"session_id": self.session_id, "command": command, **changes}, format="json")

    def test_reported_state_and_command_acknowledgement(self):
        self.assertEqual(self.client.get(self.url).data["state"], "stopped")
        self.assertIsNone(self.client.get(self.url).data["session_id"])
        self.assertEqual(self.update().status_code, 409)
        started = self.update(start=True)
        self.assertEqual(started.status_code, 200, started.data)
        self.assertEqual(started.data["playlist_name"], self.data["playlist_name"])
        self.assertIsNotNone(started.data["next_check_at"])

        pause = self.command("pause")
        self.assertEqual(pause.status_code, 200, pause.data)
        first = pause.data["command_id"]
        self.assertEqual(self.command("pause").data["command_id"], first)
        self.assertEqual(self.command("check_now").status_code, 409)
        self.assertEqual(self.update(acknowledged_command_id=first + 1).data["command_id"], first)
        paused = self.update(state="paused", next_check_at=None, acknowledged_command_id=first)
        self.assertEqual(paused.data["state"], "paused")
        self.assertIsNone(paused.data["command_id"])
        self.assertEqual(self.update(start=True).data["state"], "paused")

        check = self.command("check_now")
        self.assertEqual(check.status_code, 200, check.data)
        self.assertGreater(check.data["command_id"], first)
        self.update(state="paused", awaiting_response=True, acknowledged_command_id=check.data["command_id"])
        self.assertEqual(self.command("check_now").status_code, 409)
        self.assertEqual(self.command("resume").status_code, 200)
        self.assertIsNone(self.update(state="stopped", next_check_at=None).data["command_id"])
        self.assertEqual(self.command("check_now").status_code, 409)

    def test_restart_rejects_old_commands_and_keeps_accounts_separate(self):
        self.update(start=True)
        pause = self.command("pause")
        replacement = str(uuid4())
        self.assertEqual(self.update(start=True, session_id=replacement).status_code, 200)
        self.assertEqual(self.update(start=True).status_code, 409)
        self.assertEqual(self.update(acknowledged_command_id=pause.data["command_id"]).status_code, 409)
        self.assertEqual(self.command("pause").status_code, 409)
        response = self.client.get(self.url)
        self.assertEqual(response.data["session_id"], replacement)
        self.assertIsNone(response.data["command_id"])

        self.client.force_authenticate(self.other_user)
        self.assertIsNone(self.client.get(self.url).data["session_id"])
        self.assertEqual(self.command("pause", session_id=replacement).status_code, 409)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url).status_code, 401)
