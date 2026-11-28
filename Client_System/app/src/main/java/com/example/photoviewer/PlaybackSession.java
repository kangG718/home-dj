package com.example.photoviewer;

import org.json.JSONObject;

final class PlaybackSession {
    final String id;
    final String playlist;
    final String state;
    final String nextCheckAt;
    final boolean awaitingResponse;
    final boolean commandPending;

    PlaybackSession(JSONObject response) {
        id = response.isNull("session_id") ? "" : response.optString("session_id");
        playlist = response.optString("playlist_name");
        state = response.optString("state", "stopped");
        nextCheckAt = response.isNull("next_check_at") ? "" : response.optString("next_check_at");
        awaitingResponse = response.optBoolean("awaiting_response");
        commandPending = !response.isNull("command") && !response.optString("command").isEmpty();
    }

    boolean canControl() {
        return !id.isEmpty() && ("playing".equals(state) || isPaused());
    }

    boolean isPaused() {
        return "paused".equals(state);
    }
}
