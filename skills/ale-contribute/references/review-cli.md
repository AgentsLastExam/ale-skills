# The review CLI (`scripts/ale_review.py`)

`ale_review.py` is how you see where your Tasks stand and ask for a review, from your own terminal.
It shows the same facts as the review console page, limited to your domain. Nothing is reviewed
until you ask for it.

```bash
python3 scripts/ale_review.py <command> [target] [options]    # Python 3.10+, standard library only
```

Every command takes `--domain <domain>`, `--lang zh|en` and `--json`. Without `--domain` it uses
the `ale-tasks-<domain>` clone you are standing in, otherwise the one domain you signed in to.
`lang zh` or `lang en` keeps the language for later commands (also `ALE_REVIEW_LANG`).

## Sign in

Your domain lead gives you the server address and your domain's password. Keep both private:
the address is not published anywhere. The first sign-in stores the address:

```
$ python3 scripts/ale_review.py login music --url <address from your domain lead>
Password for domain music: ********
Signed in to music until 2027-01-07. Token saved to ~/.config/ale-review/tokens.json (only you can read it).
```

A token opens only its domain: other domains' Tasks, runs and reviews stay invisible. `logout
[domain]` deletes it. A new password for the domain ends every token made with the old one. The
same password signs in on the review console page, which then shows only your domain.

## How a Task moves

A Task version is its folder's code on GitHub plus its material on Hugging Face. Changing either
one makes a new version: a new commit on the pull request or a new `ale assets push`. Each new
version starts again from stage 1 or 2. Run records and reviews of earlier versions are kept as
history, but they no longer count.

| Stage | Waiting for | Done when |
|---|---|---|
| 1 Complete | you | the format check passed on the pull request; every `assets/` root the code uses has files on the Hub; `task.toml` does not say `blocked = true` |
| 2 Run | you | at least one complete run record of exactly this version is on the `-runs` dataset |
| 3 Review | you ask, then us | `review` was confirmed and the review finished |
| 4 Revise | you | you changed the Task as the review asked; that is a new version, back to 1 or 2 |
| 5 Passed | the maintainer | merged |

The server reads GitHub and the Hub when you ask, at most once a minute per domain. `--fresh`
forces a new read.

## Commands

### `summary` shows your domain at a glance

```
$ python3 scripts/ale_review.py summary
music · data from 3 s ago · GitHub AgentsLastExam/ale-tasks-music · Hub ale-music/ale-tasks-music

  1 Complete   2 Run   3 Review   4 Revise   5 Passed
    0            6       0          1          0

TASK                             STAGE       NEXT                                        PR     UPDATED
guitar_transcription             2 Run       run this version and upload the records     #2     1 d ago
reaper_longwayhome_mastering     4 Revise    revise (errors 3, warnings 2)               #7     5 d ago
...
review queue: 1/10 running
```

`--mine` keeps only the pull requests you opened. It uses your GitHub login from `gh`.

### `status <task>` shows one Task, step by step

```
$ python3 scripts/ale_review.py status guitar_transcription
tasks/guitar_transcription · PR #2 (a43992899) · 2 Run
code tree 131ea143 + material tree fbfe5f9e · 4 s ago

 ✓ 1 Package
     format check  success (#2)
     material      environment 2 · solution 2 · tests 6
 ✗ 2 Run
     no usable run record of this version
     older version c3cd8371: 3 episodes (3b3e002f, 6c332b5f); code and material changed since
 · 3 Review  1/3 rounds used
     20261202-c6cb2b7f-1 · revise · errors 1, warnings 5 (an older version)

Next: run this version and upload the records
  run it from a clean, pushed checkout and upload (SKILL.md section 3), then: python3 ale_review.py review guitar_transcription
```

A `<task>` is its folder name (`guitar_transcription`), its path (`tasks/guitar_transcription`) or
a path to the folder.

### `check <task>` compares your checkout with what the server sees

Run it inside your clone of the domain repository, or pass `--repo-dir`:

```
$ python3 scripts/ale_review.py check guitar_transcription --repo-dir ../ale-tasks-music
code      your HEAD's Task tree 9f02e1a0 ≠ what the server sees 131ea143 → git push
          uncommitted: tests/verify.py → commit first
material  not compared: run orbit/ale assets status tasks/guitar_transcription; it must say clean
runs      0 usable records of this version on the server
```

### `review <task>` asks for a review

First it checks the Task the same way `status` does. If anything is missing it stops and says what:

```
$ python3 scripts/ale_review.py review guitar_transcription
Cannot review tasks/guitar_transcription yet:
  ✗ no usable run record of this version (code 131ea143 + material fbfe5f9e)
      older version c3cd8371: 3 episodes (3b3e002f, 6c332b5f); code and material changed since

  run it from a clean, pushed checkout and upload (SKILL.md section 3), then: python3 ale_review.py review guitar_transcription
```

A run record counts for a version only if all of these hold:
- it was uploaded with `upload_runs.py` under that version;
- it has `result.json`, `lock.json` and `verification.json`;
- its result has a reward.

Episodes that miss any of these are listed with what is missing, and they do not count.

When the Task is ready, it shows what will be reviewed and asks you to confirm:

```
$ python3 scripts/ale_review.py review reaper_project_reproduction
tasks/reaper_project_reproduction · PR #8 (author) · round 2 of 3
runs      2: 8e1f0c2a/gpt-6.2-sol 0.59, 8e1f0c2a/claude-opus-5-5 0.0
previous  20261202-3b8e5f8f-1 (revise): errors 1, warnings 4; the reviewer checks each one again
queue     3/10 running
The result is posted to PR #8 as an "ALE 自动审核" (ALE automated review) comment and stored in the Hub -reviews dataset.
Queue this review? [y/N] y
Queued as 20261208-9d53ef (0 ahead). Usually 10–30 minutes.
  python3 ale_review.py show 20261208-9d53ef --wait
```

`--yes` skips the question (for scripts).

The limits:
- **Each version once.** Asking again for a version that was already reviewed shows that review
  again. A version is never reviewed twice.
- **Changes while queued.** If the Task changes while it waits in the queue, the request ends as
  "not started", with the reason, and you ask again.
- **Three rounds.** A Task gets at most three reviews; after that a maintainer takes it over.
- **Queue limits.** At most 10 reviews run at once, at most 5 of them from one domain, and a
  domain can make at most 30 requests a day. A review that could not be completed (an
  infrastructure failure) does not use up a round.

The review is automated and no person checks it before it is posted: it is not the maintainer's acceptance.

### `show <request id | task>` shows the result

```
$ python3 scripts/ale_review.py show 20261208-9d53ef --wait
20261208-9d53ef · tasks/reaper_project_reproduction · done · asked 2026-12-08T10:21:00+00:00
round 2 · dd80792e · revise · errors 0, warnings 2
  (compared by finding code; the reviewer rechecks every finding of the previous round, so one not reported again is usually fixed, but the summary of this round decides)
  not reported again env.missing-reference-audio (error)
  still open verify.threshold-unexplained (warning)
  new        inputs.duplicate-stem (warning)

Summary
  ...
Findings
  1. warning ...

Posted to the PR: https://github.com/AgentsLastExam/ale-tasks-music/pull/8#issuecomment-…
```

- **`--wait`** keeps checking until the review is done.
- **Comparison.** "not reported again / still open / new" compares this round's findings with
  the previous round's, by finding code. The reviewer is given the previous round's findings and
  reports one that is still there under the same code; the round's summary names the fixed ones.
- **While waiting.** `show` says how many requests are ahead in the queue, or how long ago the
  review started. Stopping `--wait` (Ctrl-C) does not stop the review.
- **Withheld findings.** A review a maintainer ran by hand shows its findings only after they
  were posted to GitHub.

### `history <task>`

Every version of the Task, newest first, with its run records and reviews.

### `requests`

The domain's recent review requests and their state.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | done |
| 1 | anything else (unknown Task, wrong arguments, cancelled) |
| 2 | the Task is not ready, or `check` found differences: the output says what |
| 3 | not signed in, wrong password, or the token is for another domain |
| 4 | limit reached (three rounds for this Task, or the domain's requests today) |
| 5 | the server could not be reached, failed, or the review failed |

## Settings

| What | How |
|---|---|
| Language | `lang zh` / `lang en`, `--lang`, `ALE_REVIEW_LANG` |
| Domain | `--domain`, `ALE_REVIEW_DOMAIN`, or the clone you are in |
| Server | stored by `login --url`; `--url` or `ALE_REVIEW_URL` for one command |
| Files | `~/.config/ale-review/tokens.json` and `config.json` (mode 600; `XDG_CONFIG_HOME` moves them) |
