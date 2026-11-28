from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('blog', '0008_recommendation_playback_result'),
    ]

    operations = [
        migrations.AddField(
            model_name='playlistrecommendation',
            name='suggested_playlist_url',
            field=models.URLField(blank=True, default='', max_length=500),
        ),
    ]
