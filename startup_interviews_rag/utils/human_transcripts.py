"""Converts a transcript into a human-readable format: a Markdown document
that reads like an interview, one line per speaker turn.

The input is a pipeline transcript (`transcripts/<id>.json`, a flat list of
{text, speaker, start, end}), which is meant for code, not for reading. This
tool is for people: reviewing transcription and diarization quality, or
sharing an episode. It only changes the layout (optional timestamps, speaker
names given by hand, a table instead of lines); it never alters the text or
the turns. Nothing in the pipeline reads its output.

    poetry run python startup_interviews_rag/utils/human_transcripts.py \
        transcripts/2vv4hHAvqnE.json --timestamps
    poetry run python startup_interviews_rag/utils/human_transcripts.py \
        transcripts/2vv4hHAvqnE.json --names SPEAKER_00=Jordi,SPEAKER_01=Marc
    poetry run python startup_interviews_rag/utils/human_transcripts.py \
        transcripts/2vv4hHAvqnE.json --table --title "Itnig roundtable"
"""

import argparse
from dataclasses import replace
from pathlib import Path

from startup_interviews_rag import container
from startup_interviews_rag.config import Settings
from startup_interviews_rag.domain.human_transcript import HumanTranscriptOptions
from startup_interviews_rag.entrypoint import cli_entrypoint


def parse_names(raw: str | None) -> dict[str, str]:
    """'SPEAKER_00=Jordi,SPEAKER_01=Marc' -> {'SPEAKER_00': 'Jordi', ...}"""
    names = {}
    for pair in (raw or "").split(","):
        if "=" in pair:
            k, v = pair.split("=", 1)
            names[k.strip()] = v.strip()
    return names


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Pipeline transcript JSON -> human-readable Markdown.")
    ap.add_argument("json_path", help="transcript written by transcribe.py (transcripts/<id>.json)")
    ap.add_argument("-o", "--output", default=None, help="output file (default: <name>.md)")
    ap.add_argument("--title", default=None, help="document title")
    ap.add_argument("--timestamps", action="store_true", help="add timestamps")
    ap.add_argument("--table", action="store_true", help="output as a Markdown table")
    ap.add_argument(
        "--names", default=None, help="rename speakers: SPEAKER_00=Jordi,SPEAKER_01=Marc"
    )
    return ap.parse_args()


@cli_entrypoint
def main() -> None:
    args = parse_args()
    src = Path(args.json_path)
    settings = replace(Settings.from_env(), transcripts_dir=src.parent)

    options = HumanTranscriptOptions(
        title=args.title or f"Transcript — {src.stem}",
        timestamps=args.timestamps,
        table=args.table,
        names=parse_names(args.names),
    )
    rendered = container.render_human_transcript(settings).execute(src.stem, options)
    if not rendered.has_speakers:
        print(
            "WARNING: the JSON has no speaker labels. Regenerate it with "
            "HF_TOKEN set to separate speakers."
        )

    out_path = Path(args.output) if args.output else src.with_suffix(".md")
    out_path.write_text(rendered.markdown, encoding="utf-8")
    print(f"{rendered.turns} turns -> {out_path}")


if __name__ == "__main__":
    main()
