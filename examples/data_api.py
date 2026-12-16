"""Official YouTube Data API v3 backend (requires a free API key).

Create a key at https://console.cloud.google.com/apis/credentials after enabling
"YouTube Data API v3", then run:

    set YOUTUBE_API_KEY=your-key-here        (Windows)
    export YOUTUBE_API_KEY=your-key-here     (macOS / Linux)
    python examples/data_api.py
"""

import os

from tubeseek import TubeSeek


def main() -> None:
    api_key = os.environ.get("YOUTUBE_API_KEY")
    if not api_key:
        raise SystemExit("Set YOUTUBE_API_KEY to run this example.")

    # backend="auto" picks the Data API automatically when api_key is given.
    with TubeSeek(api_key=api_key, language="en", region="US") as yt:
        print("Active backend:", yt.backend)

        # Trending is only available on the Data API backend.
        print("\nTrending now:")
        for video in yt.trending(limit=10):
            print(f"  - {video.title} | {video.channel_title} | {video.views_text}")

        # Search — durations and exact view counts are fetched via videos.list (enrich=True).
        results = yt.search("lofi hip hop", type="video", date="week", limit=10)
        print("\nRecent search results:")
        for video in results.videos:
            print(f"  - {video.title} | {video.duration_text} | {video.views_text}")

        # Channel + playlist
        channel = yt.channel("@LofiGirl")
        print(f"\nChannel: {channel.title} | {channel.subscribers_text} | {channel.video_count} videos")

        playlist = yt.playlist("PLD4WCKZfeUfs", limit=5)
        print(f"\nPlaylist: {playlist.title} ({playlist.video_count} videos)")
        for video in playlist.videos:
            print(f"  {video.index}. {video.title}")

        # Keyless helpers still work with a Data API client.
        print("\nRelated (keyless helper):")
        for video in yt.related("QHGrpDSp-1Y", limit=5):
            print(f"  - {video.title} | {video.channel_title}")


if __name__ == "__main__":
    main()
