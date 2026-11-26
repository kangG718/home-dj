from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('blog', '0004_playlist_recommendation')]

    operations = [
        migrations.AddField(
            model_name='playlistrecommendation',
            name='responded_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='playlistrecommendation',
            name='feedback',
            field=models.CharField(blank=True, default='', max_length=500),
        ),
    ]
