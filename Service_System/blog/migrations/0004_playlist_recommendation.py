import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('blog', '0003_alter_post_image'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='PlaylistRecommendation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('current_playlist_id', models.PositiveIntegerField()),
                ('current_playlist_name', models.CharField(max_length=120)),
                ('suggested_playlist_id', models.PositiveIntegerField()),
                ('suggested_playlist_name', models.CharField(max_length=120)),
                ('reason', models.CharField(max_length=500)),
                ('status', models.CharField(
                    choices=[('pending', '대기'), ('approved', '승인'), ('rejected', '반려'), ('closed', '종료')],
                    default='pending',
                    max_length=8,
                )),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('author', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
                ('post', models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='playlist_recommendation',
                    to='blog.post',
                )),
            ],
            options={
                'constraints': [
                    models.UniqueConstraint(
                        condition=models.Q(status='pending'),
                        fields=('author',),
                        name='one_pending_recommendation_per_author',
                    )
                ],
            },
        ),
    ]
