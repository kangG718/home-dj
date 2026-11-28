from django.db import IntegrityError, transaction
from django.db.models import F
from django.db.models.functions import Trim
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from .models import PlaylistRecommendation, Post, RecommendationPushDevice
from .forms import PostForm
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from .serializers import (
    PlaylistRecommendationDecisionSerializer, PlaylistRecommendationSerializer, PostSerializer,
    RecommendationPushDeviceSerializer, RejectedFeedbackQuerySerializer,
)

def post_list(request):
    posts = Post.objects.filter(
        published_date__lte=timezone.now()
    ).order_by('published_date')
    return render(request, 'blog/post_list.html', {'posts': posts})

def post_detail(request, pk):
    post = get_object_or_404(Post, pk=pk)
    return render(request, 'blog/post_detail.html', {'post': post})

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

def post_edit(request, pk):
    post = get_object_or_404(Post, pk=pk)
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

    def perform_create(self, serializer):
        serializer.save(author=self.request.user, published_date=timezone.now())


class PlaylistRecommendationViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = PlaylistRecommendationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        recommendations = PlaylistRecommendation.objects.filter(author=self.request.user)
        if self.action == 'list' and self.request.query_params.get('status') == 'pending':
            recommendations = recommendations.filter(status=PlaylistRecommendation.Status.PENDING)
        return recommendations.order_by('-created_at', '-pk')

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
        recommendation = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        new_status = (
            PlaylistRecommendation.Status.APPROVED
            if data['decision'] == 'approve' else PlaylistRecommendation.Status.REJECTED
        )
        # Only a pending recommendation can be answered, even with concurrent requests.
        self.get_queryset().filter(pk=recommendation.pk, status=PlaylistRecommendation.Status.PENDING).update(
            status=new_status, feedback=data['feedback'], responded_at=timezone.now(),
        )
        recommendation = self.get_object()
        if recommendation.status != new_status or recommendation.feedback != data['feedback']:
            return Response({'detail': '이미 다른 응답을 처리한 추천입니다.'}, status=status.HTTP_409_CONFLICT)
        return Response(PlaylistRecommendationSerializer(recommendation, context=self.get_serializer_context()).data)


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
