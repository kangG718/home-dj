package com.example.photoviewer;

import org.json.JSONException;
import org.json.JSONObject;

final class Recommendation {
    final long id;
    final long postId;
    final RecommendationStatus status;
    final String currentPlaylist;
    final String suggestedPlaylist;
    final String suggestedPlaylistUrl;
    final String reason;
    final String feedback;
    final String playbackResult;
    final String playbackError;
    final String closedReason;

    Recommendation(JSONObject record) throws JSONException {
        id = record.getLong("id");
        postId = record.getLong("post");
        status = RecommendationStatus.fromCode(record.getString("status"));
        currentPlaylist = record.getString("current_playlist_name");
        suggestedPlaylist = record.getString("suggested_playlist_name");
        suggestedPlaylistUrl = record.isNull("suggested_playlist_url") ? "" : record.optString("suggested_playlist_url");
        reason = record.optString("reason", "");
        feedback = record.optString("feedback", "");
        playbackResult = record.isNull("playback_result") ? "" : record.optString("playback_result");
        playbackError = record.optString("playback_error", "");
        closedReason = record.optString("closed_reason", "");
    }
}
