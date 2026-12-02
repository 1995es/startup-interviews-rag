# Stage 1: transcription

How a YouTube URL becomes a transcript with speakers and times. `transcribe.py`
downloads the audio, transcribes it, finds who speaks when and writes the conversation
as a list of speaker turns.

This is stage 1 of the pipeline.

```mermaid
flowchart TD
    U["YouTube URL"] --> M["1.1 Get the metadata"]
    M --> MJ[("meta/{id}.json")]
    U --> A["1.2 Download the audio"]
    A --> W[("audio/{id}.wav<br/>16 kHz mono")]
    W --> T["1.3 Transcribe and align the words"]
    T --> D["1.4 Diarize<br/>only with HF_TOKEN"]
    D --> B["1.5 Build the speaker turns"]
    B --> TJ[("transcripts/{id}.json")]
```

## Output

`transcripts/{id}.json` is a list of turns, in the order of the conversation. For
example:

```json
[
  {"text": "How did you find your first customers?",
   "speaker": "SPEAKER_00", "start": 312.480, "end": 314.905},
  {"text": "We called restaurants one by one. The first ten said no.",
   "speaker": "SPEAKER_01", "start": 315.210, "end": 319.764}
]
```

- `text`: the words of the turn, as Whisper wrote them. Names can be incorrect:
  stage 2 corrects them.
- `speaker`: a diarization label. It is not a name: stage 2 finds the names.
- `start`, `end`: seconds from the start of the video, rounded to milliseconds. The
  value is `null` if no word of the turn has a time.

`meta/{id}.json` keeps seven fields of `yt-dlp --dump-json`: `id`, `title`,
`upload_date`, `description`, `channel`, `duration` and `webpage_url`. It adds
`published`, the upload date as `YYYY-MM-DD`. Stage 2 uses the title and the
description to find the names of the speakers and their companies.

## 1.1 Get the metadata

yt-dlp reads the video page. It does not download the video. The script takes the
video ID from the URL (`watch?v=`, `youtu.be/`, `/shorts/` or `/embed/`). Because of
this, a second run finds `meta/{id}.json` without network access.

## 1.2 Download the audio

yt-dlp downloads the audio track. ffmpeg converts it to WAV, 16 kHz, mono, which is
the input format of Whisper. ffmpeg must be on the PATH: the step stops with an error
if it is not.

For some format strings, YouTube sends HTTP 403. The download tries three format
strings, one after the other: `bestaudio/best`, `251/140/bestaudio` and `18/best`. If
all three fail, the run stops with `AudioError`.

If all three fail with HTTP 403, update yt-dlp. An old yt-dlp gets HTTP 403 on every
full download, but `--list-formats` and a short `--test` download continue to work.
More format strings do not solve this problem.

## 1.3 Transcribe and align the words

WhisperX does this step in three operations:

1. Voice activity detection (pyannote) divides the audio into parts that contain
   speech.
2. Whisper transcribes these parts in batches of 16. The model is `large-v2`
   (`--model` changes it). The language is `--language`; without it, Whisper
   detects the language. The result is a list of segments of approximately 20 s,
   with text and times, but without word times.
3. An alignment model for the language gives a start time and an end time to each
   word. For Spanish, this model is torchaudio's wav2vec2
   `VOXPOPULI_ASR_BASE_10K_ES`. Some words, for example numbers, get no time.

The step uses the GPU (CUDA, float16) if it is available, and the CPU (int8) if not.
If the model does not load on the GPU, the step loads it again on the CPU. The CPU is
much slower. The [Colab notebook](../notebooks/h1_diarization_check.ipynb) runs this
stage on a free GPU.

## 1.4 Diarize

Diarization finds who speaks when. pyannote `speaker-diarization-3.1` gives time
intervals, each with a speaker label (`SPEAKER_00`, `SPEAKER_01`...). WhisperX then
gives each word the speaker with the largest time overlap. A word with no overlap
gets no speaker. `--min-speakers` and `--max-speakers` give pyannote limits for the
number of voices. The Itnig samples use `--min-speakers 2`.

Diarization needs `HF_TOKEN` (in the environment or in `.env`) and the accepted terms
of the pyannote model on Hugging Face. Without the token, the step writes a warning
and continues: all turns get `SPEAKER_00`. The pipeline never stops because
diarization is not available.

pyannote also gives an exclusive diarization, with one speaker at each time.
Hypothesis H1 compared it with the overlapping diarization in the Colab notebook. The
pipeline keeps the overlapping diarization, which WhisperX uses by default.

## 1.5 Build the speaker turns

The turns come from the speaker of each word, not from the speaker of each segment.
A Whisper segment is approximately 20 s long and often contains a question and its
answer. WhisperX gives a segment one speaker, so the question goes to the speaker of
the answer. In the sample video, segments gave 643 turns, against 547 real turns.

`build_turns()` (`domain/turns.py`) makes the turns in five operations:

1. It puts all the words in one sequence. A word without a speaker gets the speaker
   of its segment. If the segment has no speaker, the word gets the speaker of the
   word before it. The words before the first diarized word get the speaker of that
   word.
2. It groups adjacent words with the same speaker into runs.
3. **Smooth the runs.** Diarization often changes the speaker on one or two words. A
   run shorter than `--min-words` words (default 4) goes to the longer adjacent run.
   If the two adjacent runs have the same length, the previous run gets it. This
   operation repeats until no run changes, 10 times at most.
4. **Move each boundary to a sentence end.** A speaker change often occurs in the
   middle of a sentence. If a boundary is not at a sentence end, it moves to the
   nearest sentence end, at most 3 words forward or backward. If the two distances
   are equal, it moves forward. A sentence end is a word that ends with `.`, `!`,
   `?`, `…`, `:` or `;`, with or without a closing quote or bracket.
5. Each run becomes a turn. The text is the words of the run. The start is the time
   of the first word with a time, and the end is the time of the last word with a
   time.

If the segments have no words (the alignment did not occur), the step makes one turn
for each segment. If there are no
turns, the run stops with `TranscriptionError`.

`notebooks/min_words_diff.py` shows which turns change with a different
`--min-words`. It uses the segments that the Colab notebook saves, and it does not
need a GPU.

## Reuse and `--force`

The script does not do work again if the result is on disk:

| File | If it exists | With `--force` |
|---|---|---|
| `meta/{id}.json` | used, with no network access | yt-dlp reads it again |
| `transcripts/{id}.json` | used, with no audio and no WhisperX | transcribed again |
| `audio/{id}.wav` | used | used: the audio is never downloaded again |

If the transcript exists, the script does not load WhisperX or torch. To try other
options on an episode (for example `--model tiny`), use `--force`: the script uses
the stored audio again.

A new transcript can make the stored segmentation of stage 2 incorrect. The
validation of stage 2 finds this problem (step 2.3).
