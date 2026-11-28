package com.example.photoviewer;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

final class RecommendationApi {
    private final String endpoint;
    private final String token;

    RecommendationApi(String server, String token) {
        endpoint = server + "/api_root/";
        this.token = token;
    }

    JSONObject page(int page) throws IOException, JSONException {
        return request("GET", "recommendations/?page=" + page, null);
    }

    Recommendation pending() throws IOException, JSONException {
        JSONArray results = request("GET", "recommendations/?status=pending", null).getJSONArray("results");
        return results.length() == 0 ? null : new Recommendation(results.getJSONObject(0));
    }

    String postImageUrl(long postId) throws IOException, JSONException {
        String path = "Post/" + postId + "/";
        JSONObject post = request("GET", path, null);
        String image = post.isNull("image") ? "" : post.optString("image");
        return image.isEmpty() ? null : new URL(new URL(endpoint + path), image).toString();
    }

    PlaybackSession playbackSession() throws IOException, JSONException {
        return new PlaybackSession(request("GET", "playback-session/", null));
    }

    PlaybackSession controlPlayback(PlaybackSession session, String command) throws IOException, JSONException {
        JSONObject payload = new JSONObject().put("session_id", session.id).put("command", command);
        return new PlaybackSession(request("POST", "playback-session/", payload));
    }

    Recommendation decide(long id, boolean approve, String feedback) throws IOException, JSONException {
        JSONObject payload = new JSONObject();
        payload.put("decision", approve ? "approve" : "keep");
        if (!approve) payload.put("feedback", feedback);
        return new Recommendation(request("POST", "recommendations/" + id + "/decision/", payload));
    }

    void registerPushDevice(String firebaseToken) throws IOException, JSONException {
        request("PUT", "push-device/", new JSONObject().put("token", firebaseToken));
    }

    private JSONObject request(String method, String path, JSONObject payload) throws IOException, JSONException {
        HttpURLConnection connection = (HttpURLConnection) new URL(endpoint + path).openConnection();
        connection.setRequestMethod(method);
        connection.setConnectTimeout(5000);
        connection.setReadTimeout(5000);
        connection.setInstanceFollowRedirects(false);
        if (token != null) connection.setRequestProperty("Authorization", "Token " + token);
        try {
            if (payload != null) {
                connection.setRequestProperty("Content-Type", "application/json; charset=UTF-8");
                connection.setDoOutput(true);
                try (OutputStream output = connection.getOutputStream()) {
                    output.write(payload.toString().getBytes(StandardCharsets.UTF_8));
                }
            }
            int status = connection.getResponseCode();
            if (status != HttpURLConnection.HTTP_OK) throw new HttpError(status);
            return new JSONObject(MainActivity.readResponse(connection));
        } finally {
            connection.disconnect();
        }
    }

    static final class HttpError extends IOException {
        final int status;

        HttpError(int status) {
            super("서버 응답: " + status);
            this.status = status;
        }
    }
}
