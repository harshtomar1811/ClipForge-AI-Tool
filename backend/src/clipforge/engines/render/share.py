"""A copy of a finished clip in the exact form that Instagram asks for."""

from pathlib import Path

from clipforge.engines.media.tools import Tools, ffmpeg

# Samples that the AAC encoder puts in front of every sound.
AAC_SILENCE = 1024


def make_share_copy(tools: Tools, source: Path, output: Path) -> None:
    """Keep the pictures as they are, and write the file again around them.

    Instagram wants no edit lists: small notes in the file that say "begin a little later".
    One of these notes hides the silence at the start of every AAC sound. Without the note,
    the sound would be 21 ms late, so the same amount is cut from its beginning. The sound is
    made again with 128 kilobits, the most that Instagram keeps.
    """
    sound = f"aresample=48000,atrim=start_sample={AAC_SILENCE},asetpts=PTS-STARTPTS"
    ffmpeg(
        tools,
        [
            *("-i", str(source), "-map", "0:v:0", "-map", "0:a:0"),
            *("-c:v", "copy", "-af", sound, "-c:a", "aac", "-b:a", "128k"),
            *("-map_metadata", "-1", "-use_editlist", "0"),
            *("-movflags", "+faststart+negative_cts_offsets", "-f", "mp4", str(output)),
        ],
    )
