"""Automated checks for the photo blog REST API."""

from io import BytesIO
from tempfile import TemporaryDirectory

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

    def test_creates_pending_recommendation_for_owned_photo(self):
        response = self.client.post(self.endpoint, {**self.data, "status": "approved"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(response.data["post"], self.post.pk)
        self.assertEqual(response.data["suggested_playlist_id"], 3)
        self.assertIsNone(response.data["scene"])
        record = PlaylistRecommendation.objects.get()
        self.assertEqual(record.author, self.user)
        self.assertEqual(record.post, self.post)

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

    def new_decision_url(self, **extra):
        created = self.client.post(self.endpoint, {**self.data, **extra}, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        return reverse("playlist-recommendation-decision", args=[created.data["id"]])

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
