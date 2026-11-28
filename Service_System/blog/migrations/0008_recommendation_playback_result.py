from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("blog", "0007_recommendation_push_device"),
    ]

    operations = [
        migrations.AddField(
            model_name="playlistrecommendation",
            name="playback_result",
            field=models.CharField(
                blank=True, choices=[("playing", "재생 확인"), ("failed", "재생 실패")], max_length=7, null=True,
            ),
        ),
        migrations.AddField(
            model_name="playlistrecommendation",
            name="playback_error",
            field=models.CharField(blank=True, default="", max_length=500),
        ),
        migrations.AddField(
            model_name="playlistrecommendation",
            name="playback_reported_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddConstraint(
            model_name="playlistrecommendation",
            constraint=models.UniqueConstraint(
                condition=models.Q(status="approved", playback_result="playing"),
                fields=("author",),
                name="one_playing_recommendation_per_author",
            ),
        ),
    ]
