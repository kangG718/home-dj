package com.example.photoviewer;

import android.content.Intent;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.Button;
import android.widget.TextView;
import androidx.annotation.NonNull;
import androidx.recyclerview.widget.RecyclerView;
import java.util.List;

public class ImageAdapter extends RecyclerView.Adapter<ImageAdapter.ImageViewHolder> {
    private final List<PostItem> posts;

    public ImageAdapter(List<PostItem> posts) {
        this.posts = posts;
    }

    @NonNull
    @Override
    public ImageViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        return new ImageViewHolder(LayoutInflater.from(parent.getContext()).inflate(R.layout.item_image, parent, false));
    }

    @Override
    public void onBindViewHolder(@NonNull ImageViewHolder holder, int position) {
        PostItem post = posts.get(position);
        holder.title.setText(post.title.isEmpty() ? "제목 없음" : post.title);
        holder.date.setText(PostItem.formatDate(post.date));
        Recommendation recommendation = post.recommendation;
        RecommendationStatus.show(holder.recommendationStatus, recommendation == null ? null : recommendation.status);
        holder.imageView.setImageBitmap(post.thumbnail);
        holder.imageView.setVisibility(post.thumbnail == null ? View.GONE : View.VISIBLE);
        holder.share.setOnClickListener(view -> view.getContext().startActivity(
                Intent.createChooser(PostShare.createIntent(post), "게시물 공유")));
        holder.itemView.setOnClickListener(view -> {
            Intent intent = new Intent(view.getContext(), PostDetailActivity.class);
            intent.putExtra("title", post.title);
            intent.putExtra("text", post.text);
            intent.putExtra("date", post.date);
            intent.putExtra("image_path", post.imagePath);
            if (recommendation != null && recommendation.status != null) {
                intent.putExtra("recommendation_status", recommendation.status.code);
                intent.putExtra("recommendation_playlist", recommendation.suggestedPlaylist);
                intent.putExtra("recommendation_playlist_url", recommendation.suggestedPlaylistUrl);
                intent.putExtra("recommendation_reason", recommendation.reason);
                intent.putExtra("recommendation_playback_result", recommendation.playbackResult);
                intent.putExtra("recommendation_playback_error", recommendation.playbackError);
                intent.putExtra("recommendation_closed_reason", recommendation.closedReason);
                if (recommendation.status == RecommendationStatus.REJECTED) {
                    intent.putExtra("recommendation_feedback", recommendation.feedback);
                }
            }
            view.getContext().startActivity(intent);
        });
    }

    @Override
    public int getItemCount() {
        return posts.size();
    }

    static class ImageViewHolder extends RecyclerView.ViewHolder {
        final ImageView imageView;
        final TextView title;
        final TextView date;
        final TextView recommendationStatus;
        final Button share;

        ImageViewHolder(@NonNull View view) {
            super(view);
            imageView = view.findViewById(R.id.imageViewItem);
            title = view.findViewById(R.id.item_title);
            date = view.findViewById(R.id.item_date);
            recommendationStatus = view.findViewById(R.id.item_recommendation_status);
            share = view.findViewById(R.id.item_share);
        }
    }
}
