"""Basic synchronous usage of tubeseek — no API key required (yt-search style).

Run with:  python examples/basic.py
"""

from tubeseek import TubeSeek


def main() -> None:
    with TubeSeek(language="en", region="US") as yt:
        # 1. Search with filters and auto-pagination
        results = yt.search(
            "lofi hip hop",
            type="video",
            date="month",
            duration="long",
            features=["hd"],
            limit=5,
        )
        print(f"Found {len(results)} filtered videos:")
        for video in results.videos:
            print(f"  - {video.title} | {video.channel_title} | {video.duration_text} | {video.url}")

        # yt-search style groups on any search
        grouped = yt.search("lofi hip hop")
        print(
            f"\nGrouped results: {len(grouped.videos)} videos, {len(grouped.live)} live, "
            f"{len(grouped.shorts)} shorts, {len(grouped.channels)} channels, "
            f"{len(grouped.playlists)} playlists, {len(grouped.all)} all"
        )

        # 2. Paginate manually
        page = yt.search("python tutorial")
        print(f"\nFirst page: {len(page)} results, has_more={page.has_more}")
        next_page = page.next_page()
        if next_page is not None:
            print(f"Second page: {len(next_page)} results")

        # 3. Suggestions
        print("\nSuggestions for 'lofi':", yt.suggest("lofi")[:5])

        # 4. Video details
        video = yt.video("QHGrpDSp-1Y")
        print(f"\nVideo: {video.title}")
        print(f"  Channel: {video.channel_title} ({video.channel_id})")
        print(f"  Views: {video.views_text} | Duration: {video.duration_text} | Likes: {video.like_count}")
        print(f"  Published: {video.published_at} ({video.published_text})")
        print(f"  Keywords: {video.keywords[:5]}")
        print(f"  Category: {video.category} | Captions: {len(video.captions)} | Countries: {len(video.available_countries)}")
        print(
            f"  yt-search aliases: video_id={video.video_id}, seconds={video.seconds}, "
            f"timestamp={video.timestamp}, ago={video.ago!r}, genre={video.genre!r}, "
            f"author={video.author.title if video.author else None!r}, image={video.image}"
        )

        # 5. Related videos
        related = yt.related("QHGrpDSp-1Y", limit=5)
        print("\nRelated:")
        for item in related:
            print(f"  - {item.title} | {item.channel_title} | {item.views_text}")

        # 6. Channel and tabs
        channel = yt.channel("@LofiGirl")
        print(f"\nChannel: {channel.title} ({channel.handle})")
        print(f"  Subscribers: {channel.subscribers_text} | Videos: {channel.video_count} | Verified: {channel.verified}")

        for item in yt.channel_videos("@LofiGirl", limit=3):
            print(f"  video: {item.title}")
        for item in yt.channel_playlists("@LofiGirl", limit=3):
            print(f"  playlist: {item.title}")

        # 7. Playlist with pagination
        playlist = yt.playlist("PLD4WCKZfeUfs", limit=5)
        print(f"\nPlaylist: {playlist.title} by {playlist.channel_title} ({playlist.video_count} videos)")
        for item in playlist.videos:
            print(f"  {item.index}. {item.title}")
        if playlist.has_more:
            more = playlist.next_page()
            if more is not None:
                print(f"  Next page starts at index {more.videos[0].index}")


if __name__ == "__main__":
    main()
