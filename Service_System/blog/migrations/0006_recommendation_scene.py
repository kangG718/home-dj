from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('blog', '0005_recommendation_response')]

    operations = [
        migrations.AddField(
            model_name='playlistrecommendation',
            name='scene',
            field=models.JSONField(blank=True, null=True),
        ),
    ]
