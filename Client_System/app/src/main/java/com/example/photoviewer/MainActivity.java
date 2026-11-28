package com.example.photoviewer;

import android.Manifest;
import android.graphics.Bitmap;
import android.net.Uri;
import android.content.Intent;
import android.os.AsyncTask;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputFilter;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.inputmethod.InputMethodManager;
import android.view.inputmethod.EditorInfo;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import android.widget.RadioGroup;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.appcompat.widget.SwitchCompat;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import com.google.firebase.FirebaseApp;
import com.google.firebase.messaging.FirebaseMessaging;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;

public class MainActivity extends AppCompatActivity {
    static final String LOCAL_URL = "http://127.0.0.1:8000";
    private static final long RECOMMENDATION_CHECK_MS = 5000;
    // Set cloudUrl in the ignored local.properties file before building the cloud version.
    private static final String CLOUD_URL = BuildConfig.CLOUD_URL;
    String site_url = CLOUD_URL.isEmpty() ? LOCAL_URL : CLOUD_URL;
    TextView textView;
    CloadImage taskDownload;
    PutPost taskUpload;
    private Button loadButton;
    private Button openRecommendation;
    private String recommendationToken;
    private boolean recommendationsAvailable;
    private boolean serverNeedsLogin;
    private Recommendation pendingRecommendation;
    private AlertDialog recommendationDialog;
    private final Handler recommendationHandler = new Handler(Looper.getMainLooper());
    private final Runnable checkRecommendation = this::checkPendingRecommendation;
    private boolean historyVisible;
    private boolean checkingRecommendation;
    private boolean sendingDecision;
    private PlaybackSession playbackSession;
    private boolean checkingPlaybackSession;
    private boolean sendingPlaybackCommand;
    private long playbackRequestVersion;
    private long focusPostId;
    private long notificationRecommendationId;
    private String registeredPushToken;
    private SwitchCompat serverSwitch;
    private AlertDialog serverLoginDialog;
    private AlertDialog postDialog;
    private EditText titleInput, textInput, usernameInput, passwordInput;
    private ImageView imagePreview;
    private TextView statusText;
    private Button sendButton;
    private Uri imageUri;
    private final List<PostItem> allPosts = new ArrayList<>();
    private EditText searchInput;
    private TextView searchResult;
    private Button searchClear;
    private RecyclerView postList;
    private boolean postsLoaded;
    private boolean newestFirst = true;

    private final ActivityResultLauncher<String> pushPermission = registerForActivityResult(
            new ActivityResultContracts.RequestPermission(), granted -> {
                if (granted) connectPushNotifications();
            });

    private final ActivityResultLauncher<String> imagePicker =
            registerForActivityResult(new ActivityResultContracts.GetContent(), uri -> {
                if (uri != null && postDialog != null && postDialog.isShowing()) {
                    imageUri = uri;
                    imagePreview.setImageURI(uri);
                    statusText.setText("사진을 선택했어요.");
                }
            });

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);
        textView = findViewById(R.id.textView);
        loadButton = findViewById(R.id.btn_load);
        openRecommendation = findViewById(R.id.open_recommendation);
        openRecommendation.setOnClickListener(view -> {
            if (serverNeedsLogin) {
                showServerLogin();
            } else if (pendingRecommendation != null) {
                showRecommendationChoice(pendingRecommendation);
            }
        });
        findViewById(R.id.playback_pause).setOnClickListener(view -> {
            if (playbackSession != null) controlPlayback(playbackSession.isPaused() ? "resume" : "pause");
        });
        findViewById(R.id.playback_check_now).setOnClickListener(view -> controlPlayback("check_now"));
        searchInput = findViewById(R.id.search_input);
        searchResult = findViewById(R.id.search_result);
        searchClear = findViewById(R.id.search_clear);
        postList = findViewById(R.id.recyclerView);
        postList.setLayoutManager(new LinearLayoutManager(this));
        findViewById(R.id.open_gallery).setOnClickListener(view -> {
            ArrayList<String> paths = new ArrayList<>();
            for (PostItem post : PostOrder.sort(allPosts, newestFirst)) {
                if (post.imagePath != null && new File(post.imagePath).isFile()) paths.add(post.imagePath);
            }
            Intent intent = new Intent(this, GalleryActivity.class);
            intent.putStringArrayListExtra("image_paths", paths);
            startActivity(intent);
        });
        searchClear.setOnClickListener(view -> {
            searchInput.setText("");
            hideSearchKeyboard();
        });
        searchInput.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence text, int start, int count, int after) { }

            @Override
            public void onTextChanged(CharSequence text, int start, int before, int count) {
                applySearch();
            }

            @Override
            public void afterTextChanged(Editable text) { }
        });
        searchInput.setOnEditorActionListener((view, action, event) -> {
            if (action == EditorInfo.IME_ACTION_SEARCH) {
                hideSearchKeyboard();
                return true;
            }
            return false;
        });
        RadioGroup sortOrder = findViewById(R.id.sort_order);
        newestFirst = getPreferences(MODE_PRIVATE).getBoolean("newest_first", true);
        sortOrder.check(newestFirst ? R.id.sort_newest : R.id.sort_oldest);
        sortOrder.setOnCheckedChangeListener((group, checkedId) -> {
            newestFirst = checkedId == R.id.sort_newest;
            getPreferences(MODE_PRIVATE).edit().putBoolean("newest_first", newestFirst).apply();
            hideSearchKeyboard();
            applySearch();
        });
        applySearch();
        serverSwitch = findViewById(R.id.server_switch);
        boolean useCloud = !CLOUD_URL.isEmpty() && getPreferences(MODE_PRIVATE).getBoolean("use_cloud", true);
        serverSwitch.setChecked(useCloud);
        serverSwitch.setEnabled(!CLOUD_URL.isEmpty());
        selectServer(useCloud);
        serverSwitch.setOnCheckedChangeListener((button, cloud) -> {
            getPreferences(MODE_PRIVATE).edit().putBoolean("use_cloud", cloud).apply();
            selectServer(cloud);
            allPosts.clear();
            postsLoaded = false;
            searchInput.setText("");
            applySearch();
            startDownload(null, null);
        });
        if (!readRecommendationNotification(getIntent())) startDownload(null, null);
    }

    private void selectServer(boolean cloud) {
        if (recommendationDialog != null) recommendationDialog.dismiss();
        site_url = cloud ? CLOUD_URL : LOCAL_URL;
        recommendationToken = null;
        recommendationsAvailable = false;
        serverNeedsLogin = false;
        registeredPushToken = null;
        focusPostId = 0;
        setPendingRecommendation(null);
        playbackRequestVersion++;
        playbackSession = null;
        renderPlaybackSession();
        serverSwitch.setText(cloud ? "클라우드 서버" : "로컬 서버 (USB 연결)");
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (!readRecommendationNotification(intent)) startDownload(null, null);
    }

    private boolean readRecommendationNotification(Intent intent) {
        String id = intent.getStringExtra(RecommendationNotifications.EXTRA_ID);
        String scope = intent.getStringExtra(RecommendationNotifications.EXTRA_SCOPE);
        if (id == null || scope == null) return false;
        boolean cloud = !CLOUD_URL.isEmpty() && CLOUD_URL.equals(scope);
        if (!cloud && !"local".equals(scope)) return false;
        try {
            long parsed = Long.parseLong(id);
            if (parsed <= 0) return false;
            notificationRecommendationId = parsed;
        } catch (NumberFormatException error) {
            return false;
        }
        if (serverSwitch.isChecked() == cloud) return false;
        serverSwitch.setChecked(cloud);
        return true;
    }

    private void openNotificationRecommendation(Recommendation pending) {
        if (notificationRecommendationId == 0) return;
        long id = notificationRecommendationId;
        notificationRecommendationId = 0;
        getIntent().removeExtra(RecommendationNotifications.EXTRA_ID);
        getIntent().removeExtra(RecommendationNotifications.EXTRA_SCOPE);
        if (pending != null && pending.id == id) {
            showRecommendationChoice(pending);
        } else {
            Toast.makeText(this, "이미 처리됐거나 없는 추천이에요.", Toast.LENGTH_SHORT).show();
        }
    }

    private void connectPushNotifications() {
        if (recommendationToken == null || !recommendationsAvailable || FirebaseApp.getApps(this).isEmpty()) return;
        RecommendationNotifications.createChannel(this);
        if (!RecommendationNotifications.permissionGranted(this)) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                    && !getPreferences(MODE_PRIVATE).getBoolean("asked_push_permission", false)) {
                getPreferences(MODE_PRIVATE).edit().putBoolean("asked_push_permission", true).apply();
                pushPermission.launch(Manifest.permission.POST_NOTIFICATIONS);
            }
            return;
        }
        String server = site_url;
        String session = recommendationToken;
        FirebaseMessaging.getInstance().getToken().addOnSuccessListener(this, pushToken -> {
            if (pushToken.equals(registeredPushToken) || !server.equals(site_url)
                    || !session.equals(recommendationToken)) return;
            AsyncTask.execute(() -> {
                try {
                    new RecommendationApi(server, session).registerPushDevice(pushToken);
                    runOnUiThread(() -> {
                        if (server.equals(site_url) && session.equals(recommendationToken)) {
                            registeredPushToken = pushToken;
                        }
                    });
                } catch (IOException | JSONException ignored) {
                    // The next sync retries registration.
                }
            });
        });
    }

    @Override
    protected void onStart() {
        super.onStart();
        historyVisible = true;
        recommendationHandler.post(checkRecommendation);
    }

    @Override
    protected void onStop() {
        historyVisible = false;
        recommendationHandler.removeCallbacks(checkRecommendation);
        super.onStop();
    }

    private void setPendingRecommendation(Recommendation recommendation) {
        pendingRecommendation = recommendation;
        updateRecommendationButton();
    }

    private void updateRecommendationButton() {
        openRecommendation.setText(serverNeedsLogin ? "Home DJ 연결" : "새 추천이 도착했어요");
        openRecommendation.setVisibility(serverNeedsLogin || pendingRecommendation != null ? View.VISIBLE : View.GONE);
    }

    private void checkPendingRecommendation() {
        if (!historyVisible) return;
        recommendationHandler.postDelayed(checkRecommendation, RECOMMENDATION_CHECK_MS);
        if (!recommendationsAvailable || recommendationToken == null || taskDownload != null) return;
        String server = site_url;
        String token = recommendationToken;
        checkPlaybackSession(server, token);
        if (checkingRecommendation || sendingDecision) return;
        checkingRecommendation = true;
        new AsyncTask<Void, Void, Recommendation>() {
            private boolean succeeded;
            private boolean unauthorized;

            @Override
            protected Recommendation doInBackground(Void... unused) {
                try {
                    Recommendation recommendation = new RecommendationApi(server, token).pending();
                    succeeded = true;
                    return recommendation;
                } catch (RecommendationApi.HttpError error) {
                    unauthorized = error.status == HttpURLConnection.HTTP_UNAUTHORIZED;
                } catch (IOException | JSONException ignored) {
                    // Keep the last confirmed result during a temporary connection failure.
                }
                return null;
            }

            @Override
            protected void onPostExecute(Recommendation recommendation) {
                checkingRecommendation = false;
                if (!historyVisible || sendingDecision || taskDownload != null
                        || !server.equals(site_url) || !token.equals(recommendationToken)) return;
                if (succeeded) setPendingRecommendation(recommendation);
                if (unauthorized) startDownload(null, null);
            }
        }.execute();
    }

    private void checkPlaybackSession(String server, String token) {
        if (checkingPlaybackSession || sendingPlaybackCommand) return;
        checkingPlaybackSession = true;
        long version = playbackRequestVersion;
        AsyncTask.THREAD_POOL_EXECUTOR.execute(() -> {
            PlaybackSession fetched = null;
            boolean supported = true;
            try {
                fetched = new RecommendationApi(server, token).playbackSession();
            } catch (RecommendationApi.HttpError error) {
                supported = error.status != HttpURLConnection.HTTP_NOT_FOUND;
            } catch (IOException | JSONException ignored) {
                // Keep the last reported playback state during a temporary connection failure.
            }
            PlaybackSession result = fetched;
            boolean supportedByServer = supported;
            runOnUiThread(() -> {
                checkingPlaybackSession = false;
                if (!historyVisible || !sameServerSession(server, token) || version != playbackRequestVersion) return;
                if (result != null || !supportedByServer) {
                    playbackSession = result;
                    renderPlaybackSession();
                }
            });
        });
    }

    private boolean sameServerSession(String server, String token) {
        return !isFinishing() && !isDestroyed() && server.equals(site_url) && token.equals(recommendationToken);
    }

    private void controlPlayback(String command) {
        PlaybackSession session = playbackSession;
        String token = recommendationToken;
        if (session == null || token == null || !session.canControl() || session.commandPending
                || sendingPlaybackCommand || ("check_now".equals(command) && session.awaitingResponse)) return;
        String server = site_url;
        playbackRequestVersion++;
        sendingPlaybackCommand = true;
        renderPlaybackSession();
        AsyncTask.THREAD_POOL_EXECUTOR.execute(() -> {
            PlaybackSession updated = null;
            try {
                updated = new RecommendationApi(server, token).controlPlayback(session, command);
            } catch (IOException | JSONException ignored) {
                // An unsuccessful request can be retried after the next sync.
            }
            PlaybackSession result = updated;
            runOnUiThread(() -> {
                sendingPlaybackCommand = false;
                if (!sameServerSession(server, token)) {
                    if (!isFinishing() && !isDestroyed()) renderPlaybackSession();
                    return;
                }
                if (result != null) playbackSession = result;
                else if (historyVisible) Toast.makeText(this, R.string.playback_command_failed, Toast.LENGTH_SHORT).show();
                renderPlaybackSession();
            });
        });
    }

    private void renderPlaybackSession() {
        PlaybackSession session = playbackSession;
        View section = findViewById(R.id.playback_section);
        section.setVisibility(session == null ? View.GONE : View.VISIBLE);
        if (session == null) return;
        TextView playlist = findViewById(R.id.playback_current);
        playlist.setText(session.playlist.isEmpty() ? getString(R.string.playback_no_music)
                : getString(R.string.playback_current, session.playlist));

        boolean commandPending = sendingPlaybackCommand || session.commandPending;
        TextView next = findViewById(R.id.playback_next_check);
        if (commandPending) next.setText(R.string.playback_command_pending);
        else if (session.awaitingResponse) next.setText(R.string.playback_awaiting_response);
        else if ("starting".equals(session.state)) next.setText(R.string.playback_starting);
        else if (!session.canControl()) next.setText(R.string.playback_stopped);
        else if (session.nextCheckAt.isEmpty()) next.setText(R.string.playback_checking);
        else next.setText(getString(R.string.playback_next_check, PostItem.formatDate(session.nextCheckAt)));

        View controls = findViewById(R.id.playback_controls);
        controls.setVisibility(session.canControl() ? View.VISIBLE : View.GONE);
        Button pause = findViewById(R.id.playback_pause);
        pause.setText(session.isPaused() ? R.string.playback_resume : R.string.playback_pause);
        pause.setEnabled(!commandPending);
        findViewById(R.id.playback_check_now).setEnabled(!commandPending && !session.awaitingResponse);
    }

    private void showRecommendationChoice(Recommendation recommendation) {
        if (recommendationDialog != null && recommendationDialog.isShowing()) return;
        View content = getLayoutInflater().inflate(R.layout.dialog_recommendation, null);
        ((TextView) content.findViewById(R.id.current_music_title)).setText(recommendation.currentPlaylist);
        ((TextView) content.findViewById(R.id.suggested_music_title)).setText(recommendation.suggestedPlaylist);
        TextView reason = content.findViewById(R.id.recommendation_reason);
        reason.setText(recommendation.reason);
        reason.setVisibility(recommendation.reason.isEmpty() ? View.GONE : View.VISIBLE);
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("음악을 바꿀까요?")
                .setView(content)
                .setNeutralButton("나중에", null)
                .setPositiveButton("이 곡으로 변경", null)
                .setNegativeButton("현재 곡 유지", (ignored, which) -> showKeepFeedback(recommendation))
                .show();
        recommendationDialog = dialog;
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(
                view -> sendDecision(dialog, recommendation, true, ""));
        loadRecommendationPhoto(dialog, content, recommendation.postId);
    }

    private void loadRecommendationPhoto(AlertDialog dialog, View content, long postId) {
        ImageView image = content.findViewById(R.id.recommendation_photo);
        TextView status = content.findViewById(R.id.recommendation_photo_status);
        for (PostItem post : allPosts) {
            if (post.id == postId && post.thumbnail != null) {
                image.setImageBitmap(post.thumbnail);
                image.setVisibility(View.VISIBLE);
                status.setVisibility(View.GONE);
                return;
            }
        }
        String server = site_url;
        String token = recommendationToken;
        AsyncTask.THREAD_POOL_EXECUTOR.execute(() -> {
            Bitmap bitmap = null;
            try {
                String photoUrl = new RecommendationApi(server, token).postImageUrl(postId);
                if (photoUrl != null) {
                    File photo = PostImages.download(new File(getCacheDir(), "post_images"), photoUrl);
                    bitmap = PostImages.decode(photo.getAbsolutePath(), 800);
                }
            } catch (Exception ignored) {
                // A photo download must not block the approval controls.
            }
            Bitmap decoded = bitmap;
            runOnUiThread(() -> {
                if (isDestroyed() || recommendationDialog != dialog || !dialog.isShowing()
                        || !server.equals(site_url) || !Objects.equals(token, recommendationToken)) return;
                if (decoded == null) {
                    status.setText(R.string.recommendation_photo_unavailable);
                } else {
                    image.setImageBitmap(decoded);
                    image.setVisibility(View.VISIBLE);
                    status.setVisibility(View.GONE);
                }
            });
        });
    }

    private void showKeepFeedback(Recommendation recommendation) {
        LinearLayout fields = new LinearLayout(this);
        fields.setOrientation(LinearLayout.VERTICAL);
        int inset = (int) (24 * getResources().getDisplayMetrics().density);
        fields.setPadding(inset, 0, inset, 0);
        EditText feedback = new EditText(this);
        feedback.setHint("현재 곡을 유지하는 이유 (선택)");
        feedback.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        feedback.setFilters(new InputFilter[]{new InputFilter.LengthFilter(500)});
        feedback.setMinLines(2);
        fields.addView(feedback);
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("현재 곡을 유지할게요")
                .setView(fields)
                .setNeutralButton("취소", null)
                .setNegativeButton("의견 없이 유지", null)
                .setPositiveButton("의견 보내고 유지", null)
                .show();
        recommendationDialog = dialog;
        dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setOnClickListener(
                view -> sendDecision(dialog, recommendation, false, ""));
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(
                view -> sendDecision(dialog, recommendation, false, feedback.getText().toString().trim()));
    }

    private void sendDecision(AlertDialog dialog, Recommendation recommendation, boolean approve, String feedback) {
        if (sendingDecision) return;
        String server = site_url;
        String token = recommendationToken;
        if (token == null) {
            dialog.dismiss();
            startDownload(null, null);
            return;
        }
        sendingDecision = true;
        setDecisionEnabled(dialog, false);
        new AsyncTask<Void, Void, Recommendation>() {
            private int responseStatus;

            @Override
            protected Recommendation doInBackground(Void... unused) {
                try {
                    return new RecommendationApi(server, token).decide(recommendation.id, approve, feedback);
                } catch (RecommendationApi.HttpError error) {
                    responseStatus = error.status;
                } catch (IOException | JSONException ignored) {
                    // The same decision can be retried safely after a lost response.
                }
                return null;
            }

            @Override
            protected void onPostExecute(Recommendation saved) {
                sendingDecision = false;
                if (isFinishing() || isDestroyed()) return;
                if (saved != null || responseStatus == HttpURLConnection.HTTP_CONFLICT
                        || responseStatus == HttpURLConnection.HTTP_NOT_FOUND) {
                    dialog.dismiss();
                    setPendingRecommendation(null);
                    focusPostId = saved != null ? saved.postId : recommendation.postId;
                    searchInput.setText("");
                    hideSearchKeyboard();
                    startDownload(null, null);
                    if (saved == null) {
                        Toast.makeText(MainActivity.this, "이미 처리됐거나 없는 추천이에요.", Toast.LENGTH_SHORT).show();
                    }
                } else if (responseStatus == HttpURLConnection.HTTP_UNAUTHORIZED) {
                    dialog.dismiss();
                    startDownload(null, null);
                } else {
                    setDecisionEnabled(dialog, true);
                    Toast.makeText(MainActivity.this, "응답을 확인하지 못했어요. 다시 눌러 주세요.", Toast.LENGTH_SHORT).show();
                }
            }
        }.execute();
    }

    private void setDecisionEnabled(AlertDialog dialog, boolean enabled) {
        dialog.setCancelable(enabled);
        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setEnabled(enabled);
        dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(enabled);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(enabled);
    }

    private void hideSearchKeyboard() {
        InputMethodManager keyboard = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
        if (keyboard != null) keyboard.hideSoftInputFromWindow(searchInput.getWindowToken(), 0);
        searchInput.clearFocus();
    }

    private void applySearch() {
        String query = searchInput.getText().toString().trim();
        List<PostItem> visiblePosts = PostOrder.sort(PostSearch.filter(allPosts, query), newestFirst);
        postList.setAdapter(new ImageAdapter(visiblePosts));
        searchClear.setEnabled(searchInput.length() > 0);
        if (!postsLoaded) {
            searchResult.setText("동기화한 게시물에서 검색합니다.");
        } else if (query.isEmpty()) {
            searchResult.setText("전체 " + allPosts.size() + "개");
        } else if (visiblePosts.isEmpty()) {
            searchResult.setText("검색 결과가 없습니다. 다른 검색어를 입력해 주세요.");
        } else {
            searchResult.setText("검색 결과 " + visiblePosts.size() + "개 / 전체 " + allPosts.size() + "개");
        }
    }

    public void onClickDownload(View v) {
        startDownload(null, null);
    }

    private void showServerLogin() {
        if (serverLoginDialog != null && serverLoginDialog.isShowing()) return;
        LinearLayout fields = new LinearLayout(this);
        fields.setOrientation(LinearLayout.VERTICAL);
        int inset = (int) (24 * getResources().getDisplayMetrics().density);
        fields.setPadding(inset, 0, inset, 0);
        EditText username = new EditText(this);
        username.setHint("서버 계정");
        username.setSingleLine(true);
        fields.addView(username);
        EditText password = new EditText(this);
        password.setHint("비밀번호");
        password.setSingleLine(true);
        password.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        fields.addView(password);
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("Home DJ 연결")
                .setMessage("이 서버에 로그인하면 다음부터 이 기기에서 자동으로 연결돼요.")
                .setView(fields)
                .setNegativeButton("취소", null)
                .setPositiveButton("로그인", null)
                .show();
        serverLoginDialog = dialog;
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(button -> {
            String user = username.getText().toString().trim();
            String secret = password.getText().toString();
            if (user.isEmpty()) {
                username.setError("서버 계정을 입력해 주세요.");
                return;
            }
            if (secret.isEmpty()) {
                password.setError("비밀번호를 입력해 주세요.");
                return;
            }
            password.getText().clear();
            dialog.dismiss();
            startDownload(user, secret);
        });
    }

    private void startDownload(String username, String password) {
        if (taskDownload != null && taskDownload.getStatus() == AsyncTask.Status.RUNNING) {
            taskDownload.cancel(true);
        }
        taskDownload = new CloadImage(site_url, username, password);
        taskDownload.execute();
    }

    public void onClickUpload(View v) {
        if (postDialog != null && postDialog.isShowing()) {
            return;
        }
        View form = getLayoutInflater().inflate(R.layout.dialog_post, null);
        String sessionToken = recommendationToken;
        titleInput = form.findViewById(R.id.post_title);
        textInput = form.findViewById(R.id.post_text);
        usernameInput = form.findViewById(R.id.account_name);
        passwordInput = form.findViewById(R.id.account_password);
        usernameInput.setVisibility(sessionToken == null ? View.VISIBLE : View.GONE);
        passwordInput.setVisibility(sessionToken == null ? View.VISIBLE : View.GONE);
        imagePreview = form.findViewById(R.id.chosen_image);
        statusText = form.findViewById(R.id.upload_status);
        sendButton = form.findViewById(R.id.send_post);
        imageUri = null;
        postDialog = new AlertDialog.Builder(this)
                .setView(form)
                .setNegativeButton("닫기", null)
                .create();
        form.findViewById(R.id.choose_image).setOnClickListener(
                button -> imagePicker.launch("image/*"));
        sendButton.setOnClickListener(button -> {
            String title = titleInput.getText().toString().trim();
            String text = textInput.getText().toString().trim();
            String user = usernameInput.getText().toString().trim();
            String password = passwordInput.getText().toString();
            if (title.isEmpty() || text.isEmpty() || imageUri == null) {
                statusText.setText("제목, 내용, 사진을 모두 입력해 주세요.");
                return;
            }
            if (sessionToken == null && (user.isEmpty() || password.isEmpty())) {
                statusText.setText("서버 계정과 비밀번호를 입력해 주세요.");
                return;
            }
            if (taskUpload != null && taskUpload.getStatus() == AsyncTask.Status.RUNNING) {
                return;
            }
            taskUpload = new PutPost(site_url, sessionToken, title, text, imageUri, user, password);
            taskUpload.execute(site_url + "/api_root/Post/");
        });
        postDialog.show();
        postDialog.setCanceledOnTouchOutside(false);
        Toast.makeText(getApplicationContext(), "Upload", Toast.LENGTH_LONG).show();
    }

    private class CloadImage extends AsyncTask<Void, Integer, List<PostItem>> {
        private final String server;
        private final ServerSession session;
        private final String username;
        private final String password;
        private String token;
        private String errorMessage;
        private String recommendationError;
        private boolean loginRequired;
        private boolean loginFailed;
        private boolean legacyServer;
        private Recommendation pending;
        private int unavailableImages;

        CloadImage(String server, String username, String password) {
            this.server = server;
            this.session = new ServerSession(MainActivity.this, server, LOCAL_URL.equals(server));
            this.username = username;
            this.password = password;
        }

        @Override
        protected void onPreExecute() {
            loadButton.setEnabled(false);
            openRecommendation.setEnabled(false);
            textView.setText("동기화 중...");
        }

        @Override
        protected List<PostItem> doInBackground(Void... unused) {
            List<PostItem> posts = new ArrayList<>();
            if (username == null) {
                token = session.read();
            } else {
                try {
                    token = logIn(server, username, password);
                } catch (Exception error) {
                    loginFailed = true;
                }
                if (token != null && !isCancelled()) {
                    try {
                        session.save(token);
                    } catch (IOException error) {
                        recommendationError = "이 기기에 연결을 저장하지 못했어요.";
                    }
                }
            }
            Map<Long, Recommendation> recommendations = new HashMap<>();
            if (!loginFailed && !isCancelled()) {
                try {
                    recommendations = loadRecommendations();
                } catch (Exception error) {
                    recommendationError = "추천 상태를 불러오지 못했어요. 다시 동기화해 주세요.";
                }
            }
            HttpURLConnection conn = null;
            try {
                URL postsUrl = new URL(server + "/api_root/Post/");
                conn = (HttpURLConnection) postsUrl.openConnection();
                conn.setRequestMethod("GET");
                conn.setConnectTimeout(5000);
                conn.setReadTimeout(5000);
                int responseCode = conn.getResponseCode();
                if (responseCode != HttpURLConnection.HTTP_OK) throw new IOException("서버 응답: " + responseCode);
                JSONArray aryJson = new JSONArray(readResponse(conn));
                for (int i = 0; i < aryJson.length() && !isCancelled(); i++) {
                    JSONObject json = aryJson.getJSONObject(i);
                    String date = json.isNull("published_date") ? json.optString("created_date", "") : json.optString("published_date", "");
                    PostItem post = new PostItem(json.optLong("id"), json.optString("title", ""),
                            json.optString("text", ""), date, json.optString("image", ""));
                    post.recommendation = recommendations.get(post.id);
                    if (!post.imageUrl.isEmpty()) {
                        try {
                            File photo = PostImages.download(new File(getCacheDir(), "post_images"),
                                    new URL(postsUrl, post.imageUrl).toString());
                            post.imagePath = photo.getAbsolutePath();
                            post.thumbnail = PostImages.decode(post.imagePath, 800);
                        } catch (Exception error) {
                            unavailableImages++;
                        }
                    }
                    posts.add(post);
                }
            } catch (Exception error) {
                errorMessage = "동기화 실패: " + error.getMessage();
            } finally {
                if (conn != null) conn.disconnect();
            }
            return posts;
        }

        private Map<Long, Recommendation> loadRecommendations() throws IOException, JSONException {
            Map<Long, Recommendation> result = new HashMap<>();
            RecommendationApi api = new RecommendationApi(server, token);
            for (int page = 1; !isCancelled(); page++) {
                try {
                    JSONObject response = api.page(page);
                    JSONArray records = response.getJSONArray("results");
                    for (int i = 0; i < records.length(); i++) {
                        Recommendation recommendation = new Recommendation(records.getJSONObject(i));
                        result.put(recommendation.postId, recommendation);
                        if (recommendation.status == RecommendationStatus.PENDING) pending = recommendation;
                    }
                    if (response.isNull("next")) break;
                } catch (RecommendationApi.HttpError error) {
                    if (page == 1 && error.status == HttpURLConnection.HTTP_NOT_FOUND) {
                        legacyServer = true;
                        break;
                    }
                    if (error.status == HttpURLConnection.HTTP_UNAUTHORIZED) {
                        if (token != null) session.clear();
                        token = null;
                        loginRequired = true;
                        pending = null;
                        return new HashMap<>();
                    }
                    throw error;
                }
            }
            return result;
        }

        @Override
        protected void onPostExecute(List<PostItem> posts) {
            if (taskDownload != this || !server.equals(site_url) || isFinishing() || isDestroyed()) return;
            taskDownload = null;
            loadButton.setEnabled(true);
            openRecommendation.setEnabled(true);
            if (!Objects.equals(recommendationToken, token)) {
                registeredPushToken = null;
                playbackRequestVersion++;
                playbackSession = null;
                renderPlaybackSession();
            }
            recommendationToken = token;
            recommendationsAvailable = token != null && !legacyServer;
            serverNeedsLogin = loginRequired || loginFailed;
            if (recommendationError == null || pending != null) setPendingRecommendation(pending);
            else updateRecommendationButton();
            if (errorMessage != null) {
                textView.setText(errorMessage);
                return;
            }
            String status = posts.isEmpty() ? "불러올 게시물이 없습니다." : "이미지 로드 성공! 게시물을 눌러 자세히 보세요.";
            if (unavailableImages > 0) status += "\n사진 " + unavailableImages + "개를 불러오지 못했습니다.";
            if (loginFailed) status += "\n연결에 실패했어요. ‘Home DJ 연결’에서 다시 시도해 주세요.";
            if (recommendationError != null) status += "\n" + recommendationError;
            textView.setText(status);
            allPosts.clear();
            allPosts.addAll(posts);
            postsLoaded = true;
            applySearch();
            if (focusPostId != 0) {
                List<PostItem> ordered = PostOrder.sort(allPosts, newestFirst);
                for (int i = 0; i < ordered.size(); i++) {
                    if (ordered.get(i).id == focusPostId) {
                        postList.scrollToPosition(i);
                        break;
                    }
                }
                focusPostId = 0;
            }
            if (recommendationsAvailable) {
                if (recommendationError == null) openNotificationRecommendation(pending);
                connectPushNotifications();
            }
        }
    }

    private class PutPost extends AsyncTask<String, Void, Void> {
        private final String server, sessionToken;
        private final String title, text, user, password;
        private final Uri photo;
        private String result;
        private String savedToken;
        private boolean uploaded;

        PutPost(String server, String sessionToken, String title, String text, Uri photo,
                String user, String password) {
            this.server = server;
            this.sessionToken = sessionToken;
            this.title = title;
            this.text = text;
            this.photo = photo;
            this.user = user;
            this.password = password;
        }

        @Override
        protected void onPreExecute() {
            sendButton.setEnabled(false);
            serverSwitch.setEnabled(false);
            statusText.setText("게시 중...");
            postDialog.setCancelable(false);
            postDialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);
        }

        @Override
        protected Void doInBackground(String... urls) {
            HttpURLConnection conn = null;
            try {
                String token = sessionToken != null ? sessionToken : logIn(server, user, password);
                String boundary = "PhotoViewer" + UUID.randomUUID();
                URL urlAPI = new URL(urls[0]);
                conn = (HttpURLConnection) urlAPI.openConnection();
                conn.setRequestMethod("POST");
                conn.setDoOutput(true);
                conn.setConnectTimeout(5000);
                conn.setReadTimeout(10000);
                conn.setInstanceFollowRedirects(false);
                conn.setRequestProperty("Authorization", "Token " + token);
                conn.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + boundary);
                try (OutputStream output = conn.getOutputStream()) {
                    writeText(output, boundary, "title", title);
                    writeText(output, boundary, "text", text);
                    writeImage(output, boundary, photo);
                    output.write(("--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8));
                }
                int responseCode = conn.getResponseCode();
                uploaded = responseCode == HttpURLConnection.HTTP_CREATED;
                result = uploaded ? "게시 완료! 닫기를 누르고 동기화해 주세요."
                        : "게시 실패: 서버 응답 " + responseCode;
                if (uploaded && sessionToken == null && !isCancelled()) {
                    try {
                        new ServerSession(MainActivity.this, server, LOCAL_URL.equals(server)).save(token);
                        savedToken = token;
                    } catch (IOException error) {
                        result += "\n이 기기에 연결을 저장하지 못했어요.";
                    }
                }
            } catch (Exception error) {
                result = "게시 실패: " + error.getMessage();
            } finally {
                if (conn != null) {
                    conn.disconnect();
                }
            }
            return null;
        }

        @Override
        protected void onPostExecute(Void unused) {
            statusText.setText(result);
            sendButton.setEnabled(true);
            serverSwitch.setEnabled(!CLOUD_URL.isEmpty());
            postDialog.setCancelable(true);
            postDialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true);
            if (uploaded) {
                if (savedToken != null) recommendationToken = savedToken;
                passwordInput.getText().clear();
                textView.setText("게시 완료! 동기화 버튼을 눌러 주세요.");
            }
            taskUpload = null;
        }
    }

    private static String logIn(String server, String username, String password) throws Exception {
        HttpURLConnection connection = (HttpURLConnection)
                new URL(server + "/api-token-auth/").openConnection();
        connection.setRequestMethod("POST");
        connection.setDoOutput(true);
        connection.setConnectTimeout(5000);
        connection.setReadTimeout(5000);
        connection.setInstanceFollowRedirects(false);
        connection.setRequestProperty("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8");

        String form = "username=" + URLEncoder.encode(username, "UTF-8")
                + "&password=" + URLEncoder.encode(password, "UTF-8");
        try {
            try (OutputStream output = connection.getOutputStream()) {
                output.write(form.getBytes(StandardCharsets.UTF_8));
            }
            if (connection.getResponseCode() != HttpURLConnection.HTTP_OK) {
                throw new IOException("로그인 정보를 확인해 주세요.");
            }
            return new JSONObject(readResponse(connection)).getString("token");
        } finally {
            connection.disconnect();
        }
    }

    static String readResponse(HttpURLConnection connection) throws IOException {
        StringBuilder response = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(connection.getInputStream(), StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) response.append(line);
        }
        return response.toString();
    }

    private void writeText(OutputStream output, String boundary, String name, String value)
            throws IOException {
        String header = "--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"" + name + "\"\r\n"
                + "Content-Type: text/plain; charset=UTF-8\r\n\r\n";
        output.write(header.getBytes(StandardCharsets.UTF_8));
        output.write(value.getBytes(StandardCharsets.UTF_8));
        output.write("\r\n".getBytes(StandardCharsets.UTF_8));
    }

    private void writeImage(OutputStream output, String boundary, Uri uri)
            throws IOException {
        String mimeType = getContentResolver().getType(uri);
        if (mimeType == null) {
            mimeType = "image/jpeg";
        }
        String extension = mimeType.equals("image/png") ? ".png" : ".jpg";
        String header = "--" + boundary + "\r\n"
                + "Content-Disposition: form-data; name=\"image\"; filename=\"photo" + extension + "\"\r\n"
                + "Content-Type: " + mimeType + "\r\n\r\n";
        output.write(header.getBytes(StandardCharsets.UTF_8));

        try (InputStream input = getContentResolver().openInputStream(uri)) {
            if (input == null) {
                throw new IOException("사진을 열 수 없습니다.");
            }
            byte[] buffer = new byte[8192];
            int length;
            while ((length = input.read(buffer)) != -1) {
                output.write(buffer, 0, length);
            }
        }
        output.write("\r\n".getBytes(StandardCharsets.UTF_8));
    }

    @Override
    protected void onDestroy() {
        if (taskDownload != null) {
            taskDownload.cancel(true);
        }
        if (taskUpload != null) {
            taskUpload.cancel(true);
        }
        if (postDialog != null) {
            postDialog.dismiss();
        }
        if (serverLoginDialog != null) {
            serverLoginDialog.dismiss();
        }
        if (recommendationDialog != null) {
            recommendationDialog.dismiss();
        }
        super.onDestroy();
    }
}
