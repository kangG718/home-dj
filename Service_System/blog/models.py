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

    post = models.OneToOneField(Post, on_delete=models.CASCADE, related_name='playlist_recommendation')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    current_playlist_id = models.PositiveIntegerField()
    current_playlist_name = models.CharField(max_length=120)
    suggested_playlist_id = models.PositiveIntegerField()
    suggested_playlist_name = models.CharField(max_length=120)
    reason = models.CharField(max_length=500)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    feedback = models.CharField(max_length=500, blank=True, default='')
    scene = models.JSONField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['author'],
                condition=models.Q(status='pending'),
                name='one_pending_recommendation_per_author',
            )
        ]


class RecommendationPushDevice(models.Model):
    author = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    token = models.CharField(max_length=4096, unique=True)
