from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Case, F, Value, When
from django.db.models.functions import Trim
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from .models import PlaybackSession, PlaylistRecommendation, Post, RecommendationPushDevice
from .forms import PostForm
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, SAFE_METHODS
from rest_framework.response import Response
from rest_framework.views import APIView
from .serializers import (
    PlaybackSessionCommandSerializer, PlaybackSessionSerializer, PlaybackSessionUpdateSerializer,
    PlaylistRecommendationDecisionSerializer, PlaylistRecommendationPlaybackResultSerializer,
    PlaylistRecommendationSerializer, PostSerializer, RecommendationPushDeviceSerializer,
    RejectedFeedbackQuerySerializer,
)

def post_list(request):
    posts = Post.objects.filter(
        published_date__lte=timezone.now()
    ).order_by('published_date')
    return render(request, 'blog/post_list.html', {'posts': posts})

def post_detail(request, pk):
    post = get_object_or_404(Post, pk=pk)
    return render(request, 'blog/post_detail.html', {'post': post})

@login_required(login_url=reverse_lazy('admin:login'))
def post_new(request):
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.published_date = timezone.now()
            post.save()
            return redirect('post_detail', pk=post.pk)
    else:
        form = PostForm()
    return render(request, 'blog/post_edit.html', {'form': form})

@login_required(login_url=reverse_lazy('admin:login'))
def post_edit(request, pk):
    post = get_object_or_404(Post, pk=pk, author=request.user)
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES, instance=post)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.published_date = timezone.now()
            post.save()
            return redirect('post_detail', pk=post.pk)
    else:
        form = PostForm(instance=post)
    return render(request, 'blog/post_edit.html', {'form': form})

def js_test(request):
    return render(request, 'blog/js_test.html', {})

class IntruderImage(viewsets.ModelViewSet):
    queryset = Post.objects.all()
    serializer_class = PostSerializer
    pagination_class = None

    def get_queryset(self):
        posts = super().get_queryset()
        if self.request.method in SAFE_METHODS:
            return posts
        return posts.filter(author_id=self.request.user.pk)

    def perform_create(self, serializer):
        serializer.save(author=self.request.user, published_date=timezone.now())


class PlaylistRecommendationViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = PlaylistRecommendationSerializer
    permission_classes = [IsAuthenticated]
    pending_lifetime = timedelta(minutes=5)

    def get_queryset(self):
        recommendations = PlaylistRecommendation.objects.filter(author=self.request.user)
        if self.action == 'list' and self.request.query_params.get('status') == 'pending':
            recommendations = recommendations.filter(status=PlaylistRecommendation.Status.PENDING)
        return recommendations.order_by('-created_at', '-pk')

    def close_expired_pending(self):
        now = timezone.now()
        expired = self.get_queryset().filter(
            status=PlaylistRecommendation.Status.PENDING, created_at__lte=now - self.pending_lifetime,
        )
        if expired.exists():
            expired.update(status=PlaylistRecommendation.Status.CLOSED, closed_reason=PlaylistRecommendation.ClosedReason.EXPIRED)
        return now

    def list(self, request, *args, **kwargs):
        self.close_expired_pending()
        return super().list(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        self.close_expired_pending()
        return super().retrieve(request, *args, **kwargs)

    @action(detail=False, methods=['get'], url_path='rejected-feedback')
    def rejected_feedback(self, request):
        query = RejectedFeedbackQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        records = (
            self.get_queryset()
            .filter(
                suggested_playlist_id=query.validated_data['playlist_id'],
                status=PlaylistRecommendation.Status.REJECTED,
            )
            .alias(trimmed_feedback=Trim('feedback'))
            .exclude(trimmed_feedback='')
            .order_by(F('responded_at').desc(nulls_last=True), '-pk')[:3]
        )
        return Response({'results': self.get_serializer(records, many=True).data})

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.close_expired_pending()
        data = dict(serializer.validated_data)
        post = data.pop('post')
        recommendations = self.get_queryset()
        try:
            recommendation, created = recommendations.get_or_create(
                post=post, defaults={'author': request.user, **data},
            )
        except IntegrityError:
            if not recommendations.filter(status=PlaylistRecommendation.Status.PENDING).exists():
                raise
            return Response({'detail': '이미 응답을 기다리는 추천이 있습니다.'}, status=status.HTTP_409_CONFLICT)
        if not created and any(getattr(recommendation, field) != value for field, value in data.items()):
            return Response({'detail': '이 사진에는 이미 다른 추천이 있습니다.'}, status=status.HTTP_409_CONFLICT)
        return Response(
            self.get_serializer(recommendation).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=True, methods=['post'], serializer_class=PlaylistRecommendationDecisionSerializer)
    def decision(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        now = self.close_expired_pending()
        recommendation = self.get_object()
        data = serializer.validated_data
        new_status = (
            PlaylistRecommendation.Status.APPROVED
            if data['decision'] == 'approve' else PlaylistRecommendation.Status.REJECTED
        )
        # Only a pending recommendation can be answered, even with concurrent requests.
        self.get_queryset().filter(pk=recommendation.pk, status=PlaylistRecommendation.Status.PENDING).update(
            status=new_status, feedback=data['feedback'], responded_at=now,
        )
        recommendation = self.get_object()
        same_decision = recommendation.status == new_status or (
            new_status == PlaylistRecommendation.Status.APPROVED
            and recommendation.status == PlaylistRecommendation.Status.CLOSED
            and recommendation.playback_result == PlaylistRecommendation.PlaybackResult.PLAYING
        )
        if not same_decision or recommendation.feedback != data['feedback']:
            return Response({'detail': '이미 다른 응답을 처리한 추천입니다.'}, status=status.HTTP_409_CONFLICT)
        return Response(PlaylistRecommendationSerializer(recommendation, context=self.get_serializer_context()).data)

    @action(
        detail=True, methods=['post'], url_path='playback-result',
        serializer_class=PlaylistRecommendationPlaybackResultSerializer,
    )
    def playback_result(self, request, *args, **kwargs):
        recommendation = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = serializer.validated_data['result']
        error = serializer.validated_data['error']
        recommendations = self.get_queryset()
        target = recommendations.filter(pk=recommendation.pk)
        active = recommendations.filter(
            status=PlaylistRecommendation.Status.APPROVED,
            playback_result=PlaylistRecommendation.PlaybackResult.PLAYING,
        )
        try:
            with transaction.atomic():
                # The first write claims this report and serializes SQLite writers.
                claimed = target.filter(
                    status=PlaylistRecommendation.Status.APPROVED, playback_reported_at__isnull=True,
                ).update(playback_reported_at=timezone.now())
                if claimed:
                    if result == PlaylistRecommendation.PlaybackResult.PLAYING:
                        if recommendations.filter(
                            pk__gt=recommendation.pk, playback_result=PlaylistRecommendation.PlaybackResult.PLAYING,
                        ).exists():
                            transaction.set_rollback(True)
                            return Response(
                                {'detail': '더 최근 추천의 재생이 이미 확인됐습니다.'},
                                status=status.HTTP_409_CONFLICT,
                            )
                        active.filter(pk__lt=recommendation.pk).update(
                            status=PlaylistRecommendation.Status.CLOSED,
                            closed_reason=PlaylistRecommendation.ClosedReason.REPLACED,
                        )
                    target.update(playback_result=result, playback_error=error)
                recommendation = self.get_object()
        except IntegrityError:
            if not active.exclude(pk=recommendation.pk).exists():
                raise
            return Response({'detail': '다른 재생 결과가 먼저 저장됐습니다.'}, status=status.HTTP_409_CONFLICT)
        if recommendation.playback_result != result or recommendation.playback_error != error:
            return Response({'detail': '이 추천의 재생 결과를 저장할 수 없습니다.'}, status=status.HTTP_409_CONFLICT)
        return Response(PlaylistRecommendationSerializer(recommendation, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['post'], url_path='finish-playback')
    def finish_playback(self, request, *args, **kwargs):
        recommendation = self.get_object()
        self.get_queryset().filter(
            pk=recommendation.pk,
            status=PlaylistRecommendation.Status.APPROVED,
            playback_result=PlaylistRecommendation.PlaybackResult.PLAYING,
        ).update(status=PlaylistRecommendation.Status.CLOSED, closed_reason=PlaylistRecommendation.ClosedReason.ENDED)
        recommendation = self.get_object()
        if (
            recommendation.status != PlaylistRecommendation.Status.CLOSED
            or recommendation.playback_result != PlaylistRecommendation.PlaybackResult.PLAYING
        ):
            return Response({'detail': '재생이 확인된 추천만 종료할 수 있습니다.'}, status=status.HTTP_409_CONFLICT)
        return Response(self.get_serializer(recommendation).data)


class PlaybackSessionView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        session = PlaybackSession.objects.filter(author=request.user, is_current=True).first()
        return Response(PlaybackSessionSerializer(session or PlaybackSession()).data)

    def put(self, request):
        serializer = PlaybackSessionUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        start = data.pop('start')
        acknowledged_command_id = data.pop('acknowledged_command_id', None)
        session_id = data.pop('session_id')
        sessions = PlaybackSession.objects.filter(author=request.user)
        current = sessions.filter(is_current=True)
        with transaction.atomic():
            if start:
                # Serialize starts before checking UUID history, including on SQLite.
                current.update(is_current=F('is_current'))
                session = sessions.filter(session_id=session_id).first()
                if session is None:
                    current.update(is_current=False)
                    session = sessions.create(author=request.user, session_id=session_id, **data)
            else:
                if data['state'] == PlaybackSession.State.STOPPED:
                    data['command'] = None
                elif acknowledged_command_id is not None:
                    data['command'] = Case(
                        When(command_sequence=acknowledged_command_id, then=Value(None)), default=F('command'),
                    )
                target = current.filter(session_id=session_id)
                target.update(**data, updated_at=timezone.now())
                session = target.first()
        if session is None or not session.is_current:
            return Response({'detail': '이미 다른 재생 세션이 진행 중입니다.'}, status=status.HTTP_409_CONFLICT)
        return Response(PlaybackSessionSerializer(session).data)

    def post(self, request):
        serializer = PlaybackSessionCommandSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        command = serializer.validated_data['command']
        states = {
            PlaybackSession.Command.PAUSE: (PlaybackSession.State.PLAYING,),
            PlaybackSession.Command.RESUME: (PlaybackSession.State.PAUSED,),
            PlaybackSession.Command.CHECK_NOW: (PlaybackSession.State.PLAYING, PlaybackSession.State.PAUSED),
        }
        current = PlaybackSession.objects.filter(
            author=request.user, session_id=serializer.validated_data['session_id'], is_current=True,
        )
        available = current.filter(command__isnull=True, state__in=states[command])
        if command == PlaybackSession.Command.CHECK_NOW:
            available = available.filter(awaiting_response=False)
        with transaction.atomic():
            available.update(command=command, command_sequence=F('command_sequence') + 1)
            session = current.first()
        if session is None or session.command != command:
            return Response({'detail': '현재 재생 상태에서 이 요청을 받을 수 없습니다.'}, status=status.HTTP_409_CONFLICT)
        return Response(PlaybackSessionSerializer(session).data)


@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([IsAuthenticated])
def recommendation_push_device(request):
    devices = RecommendationPushDevice.objects
    if request.method == 'GET':
        token = devices.filter(author=request.user).values_list('token', flat=True).first()
        return Response({'token': token})

    serializer = RecommendationPushDeviceSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    token = serializer.validated_data['token']
    if request.method == 'DELETE':
        devices.filter(author=request.user, token=token).delete()
        return Response({'registered': False})

    with transaction.atomic():
        # A device token belongs to only one Home DJ account at a time.
        devices.filter(token=token).exclude(author=request.user).delete()
        devices.update_or_create(author=request.user, defaults={'token': token})
    return Response({'registered': True})
