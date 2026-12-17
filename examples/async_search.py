"""Asynchronous usage of tubeseek with AsyncTubeSeek.

Run with:  python examples/async_search.py
"""

import asyncio

from tubeseek import AsyncTubeSeek


async def main() -> None:
    async with AsyncTubeSeek(language="en", region="US") as yt:
        # Run independent requests concurrently
        results, suggestions, video = await asyncio.gather(
            yt.search("lofi hip hop", limit=5),
            yt.suggest("lofi"),
            yt.video("QHGrpDSp-1Y"),
        )

        print("Search results:")
        for item in results.videos:
            print(f"  - {item.title} | {item.channel_title} | {item.duration_text}")
        print("\nSuggestions:", suggestions[:5])
        print(
            f"\nVideo: {video.title} ({video.views_text})"
            f"\n  timestamp={video.timestamp} | ago={video.ago!r} | likes={video.likes}"
            f"\n  channel={video.channel} | captions={len(video.captions)}"
            f"\n  image={video.image}"
        )

        # Awaitable pages
        page = await yt.search("lofi hip hop")
        print(f"\nPage size: {len(page)}, has_more={page.has_more}")
        more = await page.next_page()
        if more is not None:
            print(f"Next page: {len(more)} results")

        collected = await page.collect(limit=20)
        print(f"Collected {len(collected)} items across pages")

        # Channel tabs and playlists are awaitable too
        channel = await yt.channel("@LofiGirl")
        print(f"\nChannel: {channel.title} — {channel.subscribers_text}")

        videos = await yt.channel_videos("@LofiGirl", limit=3)
        for item in videos:
            print(f"  video: {item.title}")

        playlist = await yt.playlist("PLD4WCKZfeUfs", limit=5)
        print(f"\nPlaylist: {playlist.title} ({len(playlist.videos)} loaded)")
        next_batch = await playlist.next_page()
        if next_batch is not None:
            print(f"  Next batch starts at index {next_batch.videos[0].index}")


if __name__ == "__main__":
    asyncio.run(main())
