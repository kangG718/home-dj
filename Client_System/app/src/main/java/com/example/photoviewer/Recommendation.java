package com.example.photoviewer;

import org.json.JSONException;
import org.json.JSONObject;

final class Recommendation {
    final long id;
    final long postId;
    final RecommendationStatus status;
    final String currentPlaylist;
    final String suggestedPlaylist;
    final String reason;
    final String feedback;

    Recommendation(JSONObject record) throws JSONException {
        id = record.getLong("id");
        postId = record.getLong("post");
        status = RecommendationStatus.fromCode(record.getString("status"));
        currentPlaylist = record.getString("current_playlist_name");
        suggestedPlaylist = record.getString("suggested_playlist_name");
        reason = record.optString("reason", "");
        feedback = record.optString("feedback", "");
    }
}
