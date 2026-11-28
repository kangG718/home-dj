package com.example.photoviewer;

import android.graphics.drawable.GradientDrawable;
import android.view.View;
import android.widget.TextView;

enum RecommendationStatus {
    PENDING("pending", "대기", 0xFFF7DE86),
    APPROVED("approved", "승인", 0xFFBDEBCF),
    REJECTED("rejected", "반려", 0xFFF7C8C5),
    CLOSED("closed", "종료", 0xFFD7DDDF);

    final String code;
    private final String label;
    private final int color;

    RecommendationStatus(String code, String label, int color) {
        this.code = code;
        this.label = label;
        this.color = color;
    }

    static RecommendationStatus fromCode(String code) {
        for (RecommendationStatus status : values()) {
            if (status.code.equals(code)) return status;
        }
        return null;
    }

    static void show(TextView view, RecommendationStatus status) {
        view.setVisibility(status == null ? View.GONE : View.VISIBLE);
        if (status == null) return;
        GradientDrawable badge = new GradientDrawable();
        badge.setColor(status.color);
        badge.setCornerRadius(16 * view.getResources().getDisplayMetrics().density);
        view.setBackground(badge);
        view.setTextColor(0xFF182421);
        view.setText(status.label);
    }
}
