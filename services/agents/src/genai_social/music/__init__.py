"""Music under every video (docs/decisions/0046-music-in-every-video.md).

A genial's sound card (`sound.py`) picks only from the closed lists of config/music.toml; a rotating
pool (`service.py`) turns long MiniMax tracks into beat-aligned windows, each used for one video
and then retired; the mix (`mixer.py`) is local ffmpeg with a QA gate that fails unless the voice
is clearly on top. The no-music master is always kept.
"""
