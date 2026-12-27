"""Compares speech models on your own videos: `.\\clipforge evaluate`.

The truth comes from you. Open a transcript, correct some sentences, and mark right
ones as checked. Every installed model then listens to exactly these sentences, and
its text is compared with yours.
"""

import sys
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from clipforge.core.config import REPOSITORY_ROOT, Settings, get_settings
from clipforge.db.models import AssetKind, MediaAsset, Transcript, TranscriptSegment
from clipforge.db.session import session_scope
from clipforge.engines.errors import EngineError
from clipforge.engines.speech.models import CANDIDATES, TRANSCRIPTION_MODELS, ModelStore
from clipforge.engines.speech.text import WordErrors, count_errors
from clipforge.engines.speech.types import Language, Span, WordsFile
from clipforge.tools.running import run_stage

REPORT = REPOSITORY_ROOT / "reports" / "speech-models.md"
FEWEST_WORDS = 100
NAMES = {Language.ENGLISH: "English", Language.HINDI: "Hindi", Language.HINGLISH: "Hinglish"}


@dataclass(frozen=True, slots=True)
class Sample:
    """The checked sentences of one project."""

    title: str
    language: Language
    audio: str
    sentences: list[tuple[Span, str]]


@dataclass(slots=True)
class Score:
    errors: WordErrors = field(default_factory=WordErrors)
    seconds: float = 0.0
    gpu_memory_mb: int = 0


def load_samples() -> list[Sample]:
    """From each project, the newest version that has checked sentences."""
    with session_scope() as session:
        transcripts = session.scalars(
            select(Transcript)
            .options(selectinload(Transcript.segments), selectinload(Transcript.project))
            .where(Transcript.segments.any(TranscriptSegment.is_checked))
            .order_by(Transcript.version.desc())
        ).all()
        audio = {
            asset.project_id: asset.path
            for asset in session.scalars(
                select(MediaAsset).where(MediaAsset.kind == AssetKind.AUDIO)
            )
        }
        newest: dict[tuple[object, str], Sample] = {}
        for transcript in transcripts:
            key = (transcript.project_id, transcript.language)
            if key in newest or transcript.project_id not in audio:
                continue
            newest[key] = Sample(
                title=transcript.project.title,
                language=Language(transcript.language),
                audio=audio[transcript.project_id],
                sentences=[
                    (Span(start_ms=segment.start_ms, end_ms=segment.end_ms), segment.text)
                    for segment in transcript.segments
                    if segment.is_checked and segment.end_ms > segment.start_ms
                ],
            )
        return list(newest.values())


def score_text(sample: Sample, made: WordsFile) -> WordErrors:
    """Give every recognised word to the sentence it lies closest to, then compare."""
    texts: dict[int, list[str]] = defaultdict(list)
    for word in made.words:
        middle = (word.start_ms + word.end_ms) // 2
        distances = [
            max(span.start_ms - middle, middle - span.end_ms, 0) for span, _ in sample.sentences
        ]
        texts[distances.index(min(distances))].append(word.text)
    return sum(
        (
            count_errors(correct=text, written=" ".join(texts[index]))
            for index, (_, text) in enumerate(sample.sentences)
        ),
        WordErrors(),
    )


def run_model(settings: Settings, name: str, sample: Sample, score: Score) -> None:
    result = run_stage(
        "transcribe",
        {
            "input": sample.audio,
            "output": "checks/evaluate.json",
            "language": sample.language,
            "models": {sample.language: name},
            "only": [span.model_dump() for span, _ in sample.sentences],
        },
    )
    text = settings.data_dir.joinpath(result["path"]).read_text(encoding="utf-8")
    made = WordsFile.model_validate_json(text)
    score.errors += score_text(sample, made)
    score.seconds += made.run.seconds
    score.gpu_memory_mb = max(score.gpu_memory_mb, made.run.gpu_memory_mb or 0)


def main() -> int:
    settings = get_settings()
    (settings.data_dir / "checks").mkdir(parents=True, exist_ok=True)
    store = ModelStore(settings.model_dir)
    samples = load_samples()
    if not samples:
        print("There are no checked sentences yet. Open a transcript in ClipForge, correct")
        print("some sentences or mark right ones as checked, and run this command again.")
        return 1

    lines = [
        "# Comparison of speech models",
        "",
        "Lower is better. The goals are 10% for English and 20% for Hindi and Hinglish.",
        "The model that wrote your transcript has a small advantage, because you corrected its",
        "text and kept its spelling.",
    ]
    for language, title in NAMES.items():
        chosen = [sample for sample in samples if sample.language == language]
        if not chosen:
            continue
        print(f"\n{title}: {', '.join(sample.title for sample in chosen)}")
        scores: dict[str, Score] = {}
        for name in CANDIDATES[language]:
            if not store.is_installed(name):
                print(f"  {name}: not installed. Add it with .\\clipforge models {name}")
                continue
            score = Score()
            try:
                for sample in chosen:
                    run_model(settings, name, sample, score)
            except EngineError as error:
                print(f"  {name}: {error.message}")
                continue
            scores[name] = score
            print(f"  {name}: {score.errors.rate or 0:.1%} wrong words")
        lines += _describe(settings, language, title, scores)
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved in {REPORT}")
    return 0


def _describe(
    settings: Settings, language: Language, title: str, scores: dict[str, Score]
) -> list[str]:
    if not scores:
        return []
    words = next(iter(scores.values())).errors.words
    ranked = sorted(scores, key=lambda name: scores[name].errors.rate or 0.0)
    lines = [
        *("", f"## {title}, {words} checked words", ""),
        "| Model | Wrong words | Seconds | Graphics memory |",
        "| --- | --- | --- | --- |",
    ]
    for name in ranked:
        score = scores[name]
        memory = f"{score.gpu_memory_mb / 1024:.1f} GB" if score.gpu_memory_mb else "-"
        lines.append(
            f"| {name}: {TRANSCRIPTION_MODELS[name].title} | {score.errors.rate or 0:.1%} "
            f"| {score.seconds:.0f} | {memory} |"
        )
    if words < FEWEST_WORDS:
        advice = f"Check at least {FEWEST_WORDS} words before you trust this order."
    elif len(ranked) == 1:
        advice = "Only one model is installed, so there is nothing to compare."
    else:
        setting = f"{title.lower()}_model"
        advice = (
            f"`{ranked[0]}` made the fewest errors."
            if getattr(settings, setting) == ranked[0]
            else f"To use the best one, put this in .env: `CLIPFORGE_{setting.upper()}={ranked[0]}`"
        )
    print(f"  {advice}")
    return [*lines, "", advice]


if __name__ == "__main__":
    sys.exit(main())
