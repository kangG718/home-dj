from django.urls import path, include
from rest_framework import routers
from . import views

router = routers.DefaultRouter()
router.register('Post', views.IntruderImage)
router.register('recommendations', views.PlaylistRecommendationViewSet, basename='playlist-recommendation')

urlpatterns = [
    path('', views.post_list, name='post_list'),
    path('post/<int:pk>/', views.post_detail, name='post_detail'),
    path('post/new/', views.post_new, name='post_new'),
    path('post/<int:pk>/edit/', views.post_edit, name='post_edit'),
    path('js_test/', views.js_test, name='js_test'),
    path('api_root/push-device/', views.recommendation_push_device, name='recommendation-push-device'),
    path('api_root/playback-session/', views.PlaybackSessionView.as_view(), name='playback-session'),
    path('api_root/', include(router.urls)),
]
