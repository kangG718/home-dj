package com.example.photoviewer;

import android.Manifest;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;

import androidx.core.app.NotificationCompat;
import androidx.core.content.ContextCompat;

import com.google.firebase.messaging.FirebaseMessagingService;
import com.google.firebase.messaging.RemoteMessage;

import java.io.IOException;

import org.json.JSONException;

public final class RecommendationNotifications extends FirebaseMessagingService {
    static final String CHANNEL = "home_dj_recommendations";
    static final String EXTRA_ID = "recommendation_id";
    static final String EXTRA_SCOPE = "recommendation_scope";

    static void createChannel(Context context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel channel = new NotificationChannel(CHANNEL, "Home DJ 음악 변경 제안",
                    NotificationManager.IMPORTANCE_DEFAULT);
            context.getSystemService(NotificationManager.class).createNotificationChannel(channel);
        }
    }

    static boolean permissionGranted(Context context) {
        return Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU
                || ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS)
                == PackageManager.PERMISSION_GRANTED;
    }

    @Override
    public void onMessageReceived(RemoteMessage message) {
        String id = message.getData().get(EXTRA_ID);
        String scope = message.getData().get(EXTRA_SCOPE);
        if (id == null || scope == null || !permissionGranted(this)) return;
        createChannel(this);
        Intent open = new Intent(this, MainActivity.class)
                .setFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP)
                .setData(new Uri.Builder().scheme("homedj").authority("recommendation")
                        .appendPath(scope).appendPath(id).build())
                .putExtra(EXTRA_ID, id)
                .putExtra(EXTRA_SCOPE, scope);
        PendingIntent tap = PendingIntent.getActivity(this, 0, open,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        getSystemService(NotificationManager.class).notify("home-dj-" + scope + "-" + id, 0,
                new NotificationCompat.Builder(this, CHANNEL)
                        .setSmallIcon(R.drawable.ic_home_dj_notification)
                        .setContentTitle("새 추천이 도착했어요")
                        .setContentText("Home DJ에서 음악을 바꿀지 선택해 주세요.")
                        .setContentIntent(tap)
                        .setAutoCancel(true)
                        .build());
    }

    @Override
    public void onNewToken(String token) {
        if (!permissionGranted(this)) return;
        // Save a rotated token for servers where this phone has already signed in.
        registerIfConnected(MainActivity.LOCAL_URL, token);
        registerIfConnected(BuildConfig.CLOUD_URL, token);
    }

    private void registerIfConnected(String server, String pushToken) {
        if (server.isEmpty()) return;
        String session = new ServerSession(this, server, server.equals(MainActivity.LOCAL_URL)).read();
        if (session == null) return;
        try {
            new RecommendationApi(server, session).registerPushDevice(pushToken);
        } catch (IOException | JSONException ignored) {
            // The app retries registration when it next opens.
        }
    }
}
