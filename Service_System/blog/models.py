from django.conf import settings
from django.db import models
from django.utils import timezone

class Post(models.Model):
    author = models.ForeignKey('auth.User', on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    text = models.TextField()
    created_date = models.DateTimeField(default=timezone.now)
    published_date = models.DateTimeField(blank=True, null=True)
    image = models.ImageField(upload_to='images/%Y/%m/%d/', default='images/default_error.png')

    def publish(self):
        self.published_date = timezone.now()
        self.save()

    def __str__(self):
        return self.title


class PlaylistRecommendation(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', '대기'
        APPROVED = 'approved', '승인'
        REJECTED = 'rejected', '반려'
        CLOSED = 'closed', '종료'

    class PlaybackResult(models.TextChoices):
        PLAYING = 'playing', '재생 확인'
        FAILED = 'failed', '재생 실패'

    class ClosedReason(models.TextChoices):
        EXPIRED = 'expired', '응답 기한 만료'
        ENDED = 'ended', '재생 종료'
        REPLACED = 'replaced', '다음 곡 재생'

    post = models.OneToOneField(Post, on_delete=models.CASCADE, related_name='playlist_recommendation')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    current_playlist_id = models.PositiveIntegerField()
    current_playlist_name = models.CharField(max_length=120)
    suggested_playlist_id = models.PositiveIntegerField()
    suggested_playlist_name = models.CharField(max_length=120)
    suggested_playlist_url = models.URLField(max_length=500, blank=True, default='')
    reason = models.CharField(max_length=500)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    feedback = models.CharField(max_length=500, blank=True, default='')
    scene = models.JSONField(null=True, blank=True)
    playback_result = models.CharField(max_length=7, choices=PlaybackResult.choices, null=True, blank=True)
    playback_error = models.CharField(max_length=500, blank=True, default='')
    playback_reported_at = models.DateTimeField(null=True, blank=True)
    closed_reason = models.CharField(max_length=8, choices=ClosedReason.choices, blank=True, default='')

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['author'],
                condition=models.Q(status='pending'),
                name='one_pending_recommendation_per_author',
            ),
            models.UniqueConstraint(
                fields=['author'],
                condition=models.Q(status='approved', playback_result='playing'),
                name='one_playing_recommendation_per_author',
            )
        ]


class PlaybackSession(models.Model):
    class State(models.TextChoices):
        STARTING = 'starting', '시작 중'
        PLAYING = 'playing', '재생 중'
        PAUSED = 'paused', '일시정지'
        STOPPED = 'stopped', '종료'

    class Command(models.TextChoices):
        PAUSE = 'pause', '일시정지'
        RESUME = 'resume', '계속 재생'
        CHECK_NOW = 'check_now', '지금 확인'

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    session_id = models.UUIDField()
    playlist_name = models.CharField(max_length=120, blank=True, default='')
    state = models.CharField(max_length=8, choices=State.choices, default=State.STOPPED)
    next_check_at = models.DateTimeField(null=True, blank=True)
    awaiting_response = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)
    command = models.CharField(max_length=9, choices=Command.choices, null=True, blank=True)
    command_sequence = models.PositiveBigIntegerField(default=0)
    is_current = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['author', 'session_id'], name='unique_playback_session_per_author'),
            models.UniqueConstraint(
                fields=['author'], condition=models.Q(is_current=True), name='one_current_playback_session_per_author',
            ),
        ]


class RecommendationPushDevice(models.Model):
    author = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    token = models.CharField(max_length=4096, unique=True)
