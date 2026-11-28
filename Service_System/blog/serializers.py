from zoneinfo import ZoneInfo

from blog.models import PlaylistRecommendation, Post
from rest_framework import serializers

class PostSerializer(serializers.ModelSerializer):
    class Meta:
        model = Post
        fields = ('id', 'author', 'title', 'text', 'created_date', 'published_date', 'image')
        read_only_fields = ('id', 'author', 'created_date', 'published_date')


class RecommendationSceneSerializer(serializers.Serializer):
    captured_at = serializers.DateTimeField(default_timezone=ZoneInfo('Asia/Seoul'))
    objects = serializers.ListField(child=serializers.CharField(max_length=64), max_length=80)
    period = serializers.ChoiceField(choices=('오전', '오후', '저녁'))
    season = serializers.ChoiceField(choices=('봄', '여름', '가을', '겨울'))
    weather_category = serializers.ChoiceField(choices=('화창', '흐림', '비'), allow_null=True)
    weather = serializers.CharField(max_length=120, allow_blank=True, default='')

    def validate(self, attrs):
        attrs['captured_at'] = attrs['captured_at'].isoformat()
        attrs['objects'] = sorted(set(attrs['objects']))
        return attrs


class PlaylistRecommendationSerializer(serializers.ModelSerializer):
    post = serializers.PrimaryKeyRelatedField(queryset=Post.objects.none())
    current_playlist_id = serializers.IntegerField(min_value=1, max_value=2**31 - 1)
    suggested_playlist_id = serializers.IntegerField(min_value=1, max_value=2**31 - 1)
    scene = RecommendationSceneSerializer(required=False, allow_null=True)

    class Meta:
        model = PlaylistRecommendation
        fields = (
            'id', 'post', 'current_playlist_id', 'current_playlist_name',
            'suggested_playlist_id', 'suggested_playlist_name', 'reason', 'status', 'created_at',
            'responded_at', 'feedback', 'scene',
        )
        read_only_fields = ('id', 'status', 'created_at', 'responded_at', 'feedback')

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get('request')
        if request is not None and request.user.is_authenticated:
            fields['post'].queryset = Post.objects.filter(author=request.user)
        return fields

    def validate(self, attrs):
        if attrs['current_playlist_id'] == attrs['suggested_playlist_id']:
            raise serializers.ValidationError({'suggested_playlist_id': '현재 곡과 다른 곡을 제안해 주세요.'})
        return attrs


class PlaylistRecommendationDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=('approve', 'keep'))
    feedback = serializers.CharField(max_length=500, allow_blank=True, default='')

    def validate(self, attrs):
        if attrs['decision'] == 'approve' and attrs['feedback']:
            raise serializers.ValidationError({'feedback': '현재 곡을 유지할 때 의견을 남길 수 있습니다.'})
        return attrs


class RejectedFeedbackQuerySerializer(serializers.Serializer):
    playlist_id = serializers.IntegerField(min_value=1, max_value=2**31 - 1)


class RecommendationPushDeviceSerializer(serializers.Serializer):
    token = serializers.RegexField(regex=r'\A[A-Za-z0-9:_-]+\Z', max_length=4096)
