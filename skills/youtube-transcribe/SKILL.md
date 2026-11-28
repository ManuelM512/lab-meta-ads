---
name: youtube-transcribe
description: Transcribe YouTube videos into structured Markdown knowledge files (metadata, description links, chapters, timestamped transcript, and optional on-screen screenshots). Use when the user shares a YouTube URL, asks to transcribe a YouTube video, wants to learn from or replicate what was done in a video, or asks to extract steps, commands, code, or UI actions from a YouTube tutorial.
---

# YouTube Transcribe

Turn YouTube videos into structured Markdown knowledge files in `./transcripts/` (relative to the current working directory) so you can read the full context and replicate what was done in the video.

## Workflow

1. **Transcribe the video** (run outside the sandbox if network access is restricted; always quote URLs in PowerShell because of `&`):
   ```powershell
   yt-transcribe "<URL>"
   ```
   This saves `./transcripts/<slug>_<video_id>.md` containing YAML metadata, description links, chapters, and a timestamped transcript (using YouTube captions first, with automatic `faster-whisper` local fallback if captions are unavailable).

2. **Read the generated Markdown** using `read_file` to review:
   - Links and repos mentioned in the description
   - Chapter breakdown and timestamps
   - Full timestamped transcript

3. **Extract on-screen visuals when needed**:
   Whenever the speaker references code, config files, terminal commands, diagrams, or UI clicks that are shown on screen rather than spoken in full, extract screenshots at those timestamps:
   ```powershell
   yt-transcribe "<URL>" --frame-at 02:15,04:40 --frames-only
   ```
   Or auto-extract representative frames across chapters / scene changes:
   ```powershell
   yt-transcribe "<URL>" --frames
   ```
   Then inspect the saved `.jpg` files in `./transcripts/<slug>_<video_id>_frames/` with `read_file`.

4. **Replicate or summarize**: Combine the transcript, description links, and inspected screenshots as ground truth to execute or explain the steps shown in the video.

## Useful Flags

- `--out DIR` / `-o DIR`: Save to a different directory (default: `./transcripts`)
- `--lang en,es` / `-l`: Preferred caption languages in priority order (default: `en,es`)
- `--whisper`: Force local `faster-whisper` transcription instead of YouTube captions
- `--whisper-model MODEL`: Whisper model size (`tiny`, `base`, `small`, `medium`, `large-v3`; default: `small`)
- `--no-whisper`: Fail instead of falling back to Whisper when captions are missing
- `--frames`: Auto-extract chapter or scene-change frames (capped by `--max-frames`, default `20`)
- `--frame-at T1,T2`: Extract exact timestamps (`MM:SS`, `HH:MM:SS`, or seconds)
- `--frames-only`: Extract frames and update the `## Extracted Frames` section without re-transcribing
- `--overwrite`: Re-fetch and overwrite an existing `.md` file
- `--stdout`: Print generated Markdown to stdout instead of only the saved file path
