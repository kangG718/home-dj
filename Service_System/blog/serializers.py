import re
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from blog.models import PlaybackSession, PlaylistRecommendation, Post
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
            'suggested_playlist_id', 'suggested_playlist_name', 'suggested_playlist_url',
            'reason', 'status', 'created_at',
            'responded_at', 'feedback', 'scene',
            'playback_result', 'playback_error', 'playback_reported_at', 'closed_reason',
        )
        read_only_fields = (
            'id', 'status', 'created_at', 'responded_at', 'feedback',
            'playback_result', 'playback_error', 'playback_reported_at', 'closed_reason',
        )

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get('request')
        if request is not None and request.user.is_authenticated:
            fields['post'].queryset = Post.objects.filter(author=request.user)
        return fields

    def validate_suggested_playlist_url(self, value):
        if not value:
            return value

        link = urlsplit(value)
        host = link.netloc.lower()
        query = parse_qs(link.query)
        video_ids = []
        if link.scheme == 'https' and host in {'youtube.com', 'www.youtube.com', 'm.youtube.com'}:
            if link.path == '/playlist':
                lists = query.get('list', [])
                if len(lists) == 1 and re.fullmatch(r'[A-Za-z0-9_-]{2,128}', lists[0]):
                    return value
            if link.path == '/watch':
                video_ids = query.get('v', [])
            if link.path.startswith('/shorts/'):
                video_ids = [link.path.removeprefix('/shorts/')]
        elif link.scheme == 'https' and host == 'youtu.be':
            video_ids = [link.path.removeprefix('/')]

        if len(video_ids) == 1 and re.fullmatch(r'[A-Za-z0-9_-]{11}', video_ids[0]):
            return value
        raise serializers.ValidationError('유튜브 영상이나 재생목록의 HTTPS 링크를 입력해 주세요.')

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


class PlaylistRecommendationPlaybackResultSerializer(serializers.Serializer):
    result = serializers.ChoiceField(choices=PlaylistRecommendation.PlaybackResult.choices)
    error = serializers.CharField(max_length=500, allow_blank=True, default='')

    def validate(self, attrs):
        if attrs['result'] == PlaylistRecommendation.PlaybackResult.PLAYING and attrs['error']:
            raise serializers.ValidationError({'error': '재생에 실패할 때만 오류를 남길 수 있습니다.'})
        return attrs


class RejectedFeedbackQuerySerializer(serializers.Serializer):
    playlist_id = serializers.IntegerField(min_value=1, max_value=2**31 - 1)


class PlaybackSessionSerializer(serializers.ModelSerializer):
    command_id = serializers.SerializerMethodField()

    class Meta:
        model = PlaybackSession
        fields = (
            'session_id', 'playlist_name', 'state', 'next_check_at', 'awaiting_response', 'updated_at',
            'command', 'command_id',
        )

    def get_command_id(self, session):
        return session.command_sequence if session.command else None


class PlaybackSessionUpdateSerializer(serializers.Serializer):
    session_id = serializers.UUIDField()
    playlist_name = serializers.CharField(max_length=120, allow_blank=True)
    state = serializers.ChoiceField(choices=PlaybackSession.State.choices)
    next_check_at = serializers.DateTimeField(allow_null=True)
    awaiting_response = serializers.BooleanField()
    start = serializers.BooleanField(required=False, default=False)
    acknowledged_command_id = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, required=False, allow_null=True,
    )


class PlaybackSessionCommandSerializer(serializers.Serializer):
    session_id = serializers.UUIDField()
    command = serializers.ChoiceField(choices=PlaybackSession.Command.choices)


class RecommendationPushDeviceSerializer(serializers.Serializer):
    token = serializers.RegexField(regex=r'\A[A-Za-z0-9:_-]+\Z', max_length=4096)
