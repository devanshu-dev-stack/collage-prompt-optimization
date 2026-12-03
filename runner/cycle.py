"""Compare change log entries with Current dev on equal exercise counts (RELAY.md, "Same cycle for every try").

Every entry's lessons are read from the lesson store by their addresses. Every lesson keeps only the first
CYCLE_EXERCISES_PER_CONCEPT exercises of each concept, so all lessons are scored on the same amount whoever made them.
Findings in cut exercises are dropped, titles are counted again by code, and nothing is graded again.

Usage:
    python -m runner.cycle compare --store <folder> --entries <entries.json> --out <summary.json>
where entries.json maps each change log entry id to its lesson addresses (its `links.lessons[].url`).
"""

import argparse
import gzip
import json
import re
import statistics
import sys
from pathlib import Path

from pydantic import BaseModel, ValidationError

from runner.constants import (
    CYCLE_CASES,
    CYCLE_EXERCISES_PER_CONCEPT,
    CYCLE_REFERENCE_ENTRY,
    R5_LESSON_CRITICAL,
    R5_TITLE_CHECK,
    STORED_ANSWER_FILE_NAME,
    STORED_RESULT_FILE_NAME,
)
from runner.grader_r5 import Kind, code_titles, tier_counts
from runner.judge import _field, _has_custom_instructions, check_judgement, load_config
from runner.lesson_store import _read_index
from runner.models import LessonRunResult

CHECKS_FILE = Path(__file__).resolve().parent.parent / "grader" / "checks-r5.json"
EXERCISE_REF = re.compile(r"Exercise\s+(\d+)\.(\d+)")


class Scores(BaseModel):
    source: float
    teaching: float
    serious: float
    wrong: float


class EntryResult(BaseModel):
    scores: Scores
    control: Scores
    lessons: int
    by_case: dict[str, list[int]]


class StoredRun(BaseModel):
    result: LessonRunResult
    answer: dict[str, object]


def _exercise_lists(result: LessonRunResult) -> list[tuple[str, list[object]]]:
    """(concept id, its exercises) in the order the judge numbered them."""
    ids = [str(_field(c, "_id") or "") for c in result.concepts]
    return [(i, list(result.exercises_by_concept.get(i, []))) for i in ids]


def _cut_plan(result: LessonRunResult) -> set[tuple[int, int]]:
    """(concept number, exercise number) of every exercise past the first CYCLE_EXERCISES_PER_CONCEPT of its concept."""
    return {(n, m) for n, (_, exs) in enumerate(_exercise_lists(result), start=1)
            for m in range(CYCLE_EXERCISES_PER_CONCEPT + 1, len(exs) + 1)}


def _in_cut(item: dict[str, object], cut: set[tuple[int, int]]) -> bool:
    return any((int(c), int(e)) in cut for c, e in EXERCISE_REF.findall(str(item.get("location", ""))))


def _items(answer: dict[str, object], key: str) -> list[dict[str, object]]:
    found = answer.get(key)
    return [item for item in found if isinstance(item, dict)] if isinstance(found, list) else []


def _rescore(run: StoredRun) -> tuple[int, int, int, int, int]:
    """Source score, teaching score, serious findings, serious findings in kept exercises, kept exercises."""
    cut = _cut_plan(run.result)
    kept = {cid: [e for m, e in enumerate(exs, start=1) if (n, m) not in cut]
            for n, (cid, exs) in enumerate(_exercise_lists(run.result), start=1)}
    short = run.result.model_copy(update={"exercises_by_concept": kept})
    problems = [p for p in _items(run.answer, "problems") if p.get("check") != R5_TITLE_CHECK and not _in_cut(p, cut)]
    examples = [x for x in _items(run.answer, "examples") if not _in_cut(x, cut)]
    all_problems = problems + code_titles(short)
    answer = {**run.answer, "problems": all_problems, "examples": examples}
    side = check_judgement(json.dumps(answer), len(run.result.concepts), load_config(CHECKS_FILE), _has_custom_instructions(run.result))
    tiers = tier_counts(all_problems, Kind.LESSON, int(side.made_up_examples or 0))
    wrong = sum(1 for p in problems if p.get("check") in R5_LESSON_CRITICAL and EXERCISE_REF.match(str(p.get("location", ""))))
    return side.score, side.teaching_score or 0, tiers["critical"], wrong, sum(len(e) for e in kept.values())


def _load(store: Path, urls: list[str]) -> dict[str, list[StoredRun]]:
    index = _read_index(store).lessons
    by_url = {lesson.lesson_url: (lesson_id, lesson.case_id) for lesson_id, lesson in index.items()}
    runs: dict[str, list[StoredRun]] = {case: [] for case in CYCLE_CASES}
    for url in urls:
        if url not in by_url:
            raise ValueError(f"No stored lesson for {url}.")
        lesson_id, case = by_url[url]
        if case not in runs:
            continue
        folder = store / lesson_id
        result = LessonRunResult.model_validate_json(gzip.decompress((folder / STORED_RESULT_FILE_NAME).read_bytes()))
        runs[case].append(StoredRun(result=result, answer=json.loads((folder / STORED_ANSWER_FILE_NAME).read_text(encoding="utf-8"))))
    return runs


def _scores(rows: dict[str, list[tuple[int, int, int, int, int]]]) -> Scores:
    def mean_of(i: int) -> float:
        return round(statistics.mean(statistics.mean(r[i] for r in rs) for rs in rows.values()), 1)
    made = sum(r[4] for rs in rows.values() for r in rs)
    wrong = sum(r[3] for rs in rows.values() for r in rs)
    return Scores(source=mean_of(0), teaching=mean_of(1), serious=mean_of(2), wrong=round(wrong / made, 2) if made else 0.0)


def compare(store: Path, entries: dict[str, list[str]]) -> dict[str, EntryResult]:
    reference = _load(store, entries[CYCLE_REFERENCE_ENTRY])
    out: dict[str, EntryResult] = {}
    for entry_id, urls in entries.items():
        if entry_id == CYCLE_REFERENCE_ENTRY:
            continue
        runs = _load(store, urls)
        if not all(runs[case] for case in CYCLE_CASES):
            continue  # Compared only once it has a lesson for every test case.
        mine = {case: [_rescore(r) for r in runs[case]] for case in CYCLE_CASES}
        dev = {case: [_rescore(r) for r in reference[case]] for case in CYCLE_CASES}
        out[entry_id] = EntryResult(scores=_scores(mine), control=_scores(dev), lessons=sum(len(r) for r in runs.values()),
                                    by_case={case: [r[0] for r in rows] for case, rows in mine.items()})
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare change log entries with Current dev on equal exercise counts.")
    commands = parser.add_subparsers(dest="command", required=True)
    cmp = commands.add_parser("compare")
    cmp.add_argument("--store", type=Path, required=True)
    cmp.add_argument("--entries", type=Path, required=True, help="JSON: change log entry id -> its lesson addresses.")
    cmp.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        entries = json.loads(args.entries.read_text(encoding="utf-8"))
        if not isinstance(entries, dict) or CYCLE_REFERENCE_ENTRY not in entries:
            raise ValueError(f"The entries file needs a '{CYCLE_REFERENCE_ENTRY}' list.")
        results = compare(args.store, {str(k): [str(u) for u in v] for k, v in entries.items()})
    except (OSError, ValidationError, ValueError, json.JSONDecodeError) as error:
        print(f"Cannot compare: {error}", file=sys.stderr)
        return 2
    args.out.write_text(json.dumps({k: v.model_dump() for k, v in results.items()}, indent=1) + "\n", encoding="utf-8")
    for entry_id, r in sorted(results.items(), key=lambda kv: -kv[1].scores.source):
        print(f"{entry_id:28} source {r.scores.source} (dev {r.control.source})  serious {r.scores.serious} (dev {r.control.serious})  lessons {r.lessons}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
