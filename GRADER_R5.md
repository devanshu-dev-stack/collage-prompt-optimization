# Grader revision 5

A stricter grader, first used for round 2 (teacher material through Live prompts and #2325,
December 2026). The relay checks in RELAY.md still use the regular judge (JUDGE.md,
ASSESSMENT_JUDGE.md); this one is for studies where accuracy matters most.

## What changes from the regular judge

- **Points by harm to the student.** Critical findings cost 10 points, major ones 5 and minor
  ones 1. Which check is in which group is in `runner/constants.py` (`R5_*`).
  - Critical, lessons: a wrong fact (including a wrong answer key, worked answer, hint or
    marking guide), a made-up or misattributed quote, a question with more than one right
    answer or none (`x14`).
  - Critical, assessments: a wrong answer key (`q13`), more than one right answer (`q14`),
    and the other checks listed in `R5_ASSESS_CRITICAL`.
- **A wrong answer key counts once**, as a wrong fact (lessons) or `q13` (assessments).
- **Numbers are re-computed.** The judge runs Python on every number, unit and formula before
  deciding on it.
- **A second grader checks every critical finding** and drops the ones that do not hold up
  (in round 2 it dropped about 1 in 5).
- **Code counts what code can count.** Lesson titles over 7 words, or exercises with no title
  (`x17`), and the number and types of quiz questions (`a11`). The judge keeps only the
  thinking levels for `a11`.
- **Implausible options or giveaway wording** is a new minor teaching check (`x22`).

`grader/checks-r5.json` holds the lesson checks and points used for scoring.
`grader/checks-r5-prompt.json` is the same list without `x17`, for the judge's prompt, since
code counts titles.

## Steps, per lesson or quiz

1. Build the judge's prompt with the regular commands:
   - Lesson: `python -m runner.judge prompt --result <result.json> --case-dir test-set/<case> --checks grader/checks-r5-prompt.json --out <dir>/<name>-prompt.md`
   - Quiz: `python -m runner.assessment_judge prompt --result <result.json> --case-dir test-set/<case> --out <dir>/<name>-prompt.md`
2. One judge agent per item writes `<dir>/<name>-answer.json`. On top of the prompt, it is told:
   - Re-compute any answer key, worked answer, explanation, feedback, marking guide, hint or
     example with a number, unit or formula with Python, and say what it computed.
   - A wrong answer key counts once (as `factual_error` for lessons, `q13` for quizzes), never
     also as `x14` or `q6`.
   - Quizzes only: for `a11`, judge only the thinking levels.
   - Open at most 8 images. Change no other file and run no git or network command.
3. Build the second grader's prompt:
   `python -m runner.grader_r5 verify-prompt lesson|assess --answer <dir>/<name>-answer.json --prompt <dir>/<name>-prompt.md --out <dir>/<name>-verify-prompt.md`
   If it says 0 critical findings, skip to step 5.
4. One second-grader agent reads that prompt and writes `<dir>/<name>-verify-answer.json`.
5. Work out the final score:
   - Lesson: `python -m runner.grader_r5 finalize-lesson --name <name> --dir <dir> --result <result.json> --checks grader/checks-r5.json`
   - Quiz: `python -m runner.grader_r5 finalize-assess --name <name> --dir <dir> --result <result.json> --case-dir test-set/<case>`

Each writes `<name>-final.json` (the findings after the second pass and the code checks) and
`<name>-side.json`: the regular scores plus `tiers` (critical, major and minor counts),
`second_pass` (how many critical findings were checked and dropped) and, for lessons,
`critical_in_practice` (critical findings inside exercises).

## Reading the results

AI output changes from run to run. With 3 runs per version, treat score gaps under about
3 to 5 points as noise. Say which AI model each version ran on: a version's own model is part
of what is compared.
