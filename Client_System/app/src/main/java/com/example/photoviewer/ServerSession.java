package com.example.photoviewer;

import android.content.Context;
import android.util.AtomicFile;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

final class ServerSession {
    private final String server;
    private final AtomicFile tokenFile;

    ServerSession(Context context, String server, boolean local) {
        this.server = server;
        tokenFile = new AtomicFile(new File(context.getNoBackupFilesDir(),
                local ? "local_server_session" : "cloud_server_session"));
    }

    String read() {
        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(tokenFile.openRead(), StandardCharsets.UTF_8))) {
            if (!server.equals(reader.readLine())) return null;
            String token = reader.readLine();
            return token != null && token.matches("[0-9a-f]{40}") ? token : null;
        } catch (IOException error) {
            return null;
        }
    }

    void save(String token) throws IOException {
        FileOutputStream output = tokenFile.startWrite();
        try {
            output.write((server + "\n" + token + "\n").getBytes(StandardCharsets.UTF_8));
            tokenFile.finishWrite(output);
        } catch (IOException error) {
            tokenFile.failWrite(output);
            throw error;
        }
    }

    void clear() {
        tokenFile.delete();
    }
}
