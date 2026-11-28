package com.example.photoviewer;

import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.widget.ImageView;
import android.widget.TextView;
import android.widget.Toast;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import java.net.URI;
import java.net.URISyntaxException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class PostDetailActivity extends AppCompatActivity {
    private final ExecutorService imageLoader = Executors.newSingleThreadExecutor();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_post_detail);
        View root = findViewById(R.id.detail_root);
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, windowInsets) -> {
            Insets bars = windowInsets.getInsets(WindowInsetsCompat.Type.systemBars());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return windowInsets;
        });
        findViewById(R.id.detail_back).setOnClickListener(view -> finish());
        String title = getIntent().getStringExtra("title");
        String text = getIntent().getStringExtra("text");
        ((TextView) findViewById(R.id.detail_title)).setText(title == null || title.isEmpty() ? "제목 없음" : title);
        ((TextView) findViewById(R.id.detail_text)).setText(text == null || text.isEmpty() ? "본문이 없습니다." : text);
        ((TextView) findViewById(R.id.detail_date)).setText(PostItem.formatDate(getIntent().getStringExtra("date")));
        TextView recommendationStatusView = findViewById(R.id.detail_recommendation_status);
        RecommendationStatus recommendationStatus = RecommendationStatus.fromCode(getIntent().getStringExtra("recommendation_status"));
        RecommendationStatus.show(recommendationStatusView, recommendationStatus);
        if (recommendationStatus == RecommendationStatus.CLOSED
                && "expired".equals(getIntent().getStringExtra("recommendation_closed_reason"))) {
            recommendationStatusView.setText(R.string.detail_recommendation_expired);
        }
        showRecommendationDetails(getIntent());
        String feedback = getIntent().getStringExtra("recommendation_feedback");
        if (feedback != null && !feedback.isEmpty()) {
            findViewById(R.id.detail_feedback_section).setVisibility(View.VISIBLE);
            ((TextView) findViewById(R.id.detail_feedback)).setText(feedback);
        }
        ImageView image = findViewById(R.id.detail_image);
        TextView imageStatus = findViewById(R.id.detail_image_status);
        String path = getIntent().getStringExtra("image_path");
        imageLoader.execute(() -> {
            Bitmap decoded = PostImages.decode(path, 2400);
            runOnUiThread(() -> {
                if (isFinishing() || isDestroyed()) return;
                if (decoded == null) {
                    image.setVisibility(View.GONE);
                    imageStatus.setText("사진을 불러올 수 없습니다. 목록에서 다시 동기화해 주세요.");
                } else {
                    image.setImageBitmap(decoded);
                    imageStatus.setVisibility(View.GONE);
                }
            });
        });
    }

    private void showRecommendationDetails(Intent intent) {
        String playlist = intent.getStringExtra("recommendation_playlist");
        if (playlist == null || playlist.isEmpty()) return;
        findViewById(R.id.detail_recommendation_section).setVisibility(View.VISIBLE);
        ((TextView) findViewById(R.id.detail_recommendation_playlist)).setText(playlist);
        String reason = intent.getStringExtra("recommendation_reason");
        if (reason != null && !reason.isEmpty()) {
            TextView reasonView = findViewById(R.id.detail_recommendation_reason);
            reasonView.setText(reason);
            reasonView.setVisibility(View.VISIBLE);
        }
        String result = intent.getStringExtra("recommendation_playback_result");
        TextView resultView = findViewById(R.id.detail_playback_result);
        if ("playing".equals(result)) {
            resultView.setText(R.string.detail_playback_started);
            resultView.setVisibility(View.VISIBLE);
        } else if ("failed".equals(result)) {
            String error = intent.getStringExtra("recommendation_playback_error");
            resultView.setText(error == null || error.isEmpty() ? getString(R.string.detail_playback_failed)
                    : getString(R.string.detail_playback_failed_reason, error));
            resultView.setVisibility(View.VISIBLE);
        }
        String url = intent.getStringExtra("recommendation_playlist_url");
        if (isYouTubeLink(url)) {
            View link = findViewById(R.id.detail_playlist_link);
            link.setVisibility(View.VISIBLE);
            link.setOnClickListener(view -> {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                } catch (ActivityNotFoundException exception) {
                    Toast.makeText(this, R.string.detail_playlist_link_unavailable, Toast.LENGTH_SHORT).show();
                }
            });
        }
    }

    static boolean isYouTubeLink(String address) {
        if (address == null || address.isEmpty()) return false;
        try {
            URI link = new URI(address);
            if (!"https".equalsIgnoreCase(link.getScheme()) || link.getRawUserInfo() != null || link.getPort() != -1) {
                return false;
            }
            String host = link.getHost();
            String path = link.getRawPath();
            if (path == null) return false;
            if ("youtu.be".equalsIgnoreCase(host)) return path.matches("/[A-Za-z0-9_-]{11}");
            boolean youtube = "youtube.com".equalsIgnoreCase(host) || "www.youtube.com".equalsIgnoreCase(host)
                    || "m.youtube.com".equalsIgnoreCase(host);
            return youtube && ("/watch".equals(path) || "/playlist".equals(path)
                    || path.matches("/shorts/[A-Za-z0-9_-]{11}"));
        } catch (URISyntaxException exception) {
            return false;
        }
    }

    @Override
    protected void onDestroy() {
        imageLoader.shutdownNow();
        super.onDestroy();
    }
}
