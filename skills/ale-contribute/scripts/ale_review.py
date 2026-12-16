#!/usr/bin/env python3
"""ale-review: check where your ALE Task stands and ask for a review (standard library only).

    python3 ale_review.py login <domain>
    python3 ale_review.py summary [--mine]
    python3 ale_review.py status  <task>
    python3 ale_review.py check   <task> [--repo-dir DIR]
    python3 ale_review.py review  <task> [--yes]
    python3 ale_review.py show    <request id | task> [--wait]
    python3 ale_review.py history <task>
    python3 ale_review.py requests
    python3 ale_review.py lang    zh|en
    python3 ale_review.py logout  [<domain>]

Every command takes --domain (default: the domain you signed in to, or the ale-tasks-<domain>
repository you are in), --lang zh|en and --json. See references/review-cli.md.

Exit codes: 0 done · 2 the Task is not ready · 3 not signed in / other domain · 4 limit reached ·
5 server unreachable or failed · 1 anything else.
"""
import argparse
import getpass
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# The server address is not in this file: your domain lead gives it with the password; `login --url` keeps it.
HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "ale-review"
TOKENS = HOME / "tokens.json"
CONFIG = HOME / "config.json"
EXIT = {"ok": 0, "other": 1, "not_ready": 2, "auth": 3, "limit": 4, "server": 5}
WAIT_SECONDS = 20

# ---- words ---------------------------------------------------------------------------------
TEXT = {
    "zh": {
        "stage": {"prepare": "1 待补齐", "run": "2 待跑分", "review": "3 待审核", "revise": "4 待返修", "passed": "5 已通过", "na": "—"},
        "stage_head": "  1 待补齐   2 待跑分   3 待审核   4 待返修   5 已通过",
        "stuck": {"format": "格式检查未过", "assets": "HF 缺素材", "blocked": "声明受阻", "legacy": "旧格式 task.yaml"},
        "next": {
            "complete_package": "补齐任务包：{stuck}", "upload_run": "跑这个版本并上传运行记录",
            "ask_review": "可以申请审核：review {task}", "in_review": "审核中（{request}）",
            "revise": "按审核意见修改（{error} 个必须改，{warning} 个建议）", "await_merge": "等维护者合并", "none": "—"},
        "password": "领域 {domain} 的密码：", "signed_in": "已登录 {domain}，有效期到 {until}。令牌存在 {path}（仅你可读）。",
        "owner_scope": "（这是负责人密码，可查看所有领域）",
        "signed_out": "已退出 {domain}。", "not_signed": "没有 {domain} 的登录：{prog} login {domain}",
        "lang_set": "语言已设为中文。", "need_domain": "不知道是哪个领域：加 --domain <domain>，或先 login。",
        "checked": "{domain} · 数据时间 {age} · GitHub {repo} · HF {assets}",
        "queue": "审核队列：运行中 {running}/{max}",
        "cols": ("任务", "阶段", "下一步", "PR", "更新"),
        "no_tasks": "这个领域还没有任务。", "mine_unknown": "--mine 需要 gh 已登录（gh auth status）。",
        "pr": "PR #{n}（{author}）", "no_pr": "没有打开的 PR", "on_main": "已在 main",
        "version": "代码树 {code} + 素材树 {material}",
        "s1": "1 任务包", "s2": "2 跑分", "s3": "3 审核",
        "format_line": "格式检查  {state}（{source}）", "format_none": "格式检查  还没有结果",
        "via_console": "，GitHub 没跑，中控台代跑",
        "assets_line": "素材      {roots}", "assets_missing": "{root} 缺", "blocked_line": "task.toml 声明 blocked = true：{reason}",
        "legacy_line": "仍是旧格式 task.yaml",
        "runs_ok": "本版本有 {n} 条可用运行记录：{list}", "runs_none": "本版本还没有可用的运行记录",
        "runs_bad": "本版本记录不完整：{list}", "runs_other": "旧版本 {version}：{n} 条（{runs}），之后改了 {differs}",
        "differs": {"code": "代码", "material": "素材"},
        "problem": {"no_result": "缺 result.json", "no_lock": "缺 lock.json", "no_verification": "缺 verification.json",
                    "no_reward": "没有 reward"},
        "rounds": "已审 {used} 轮", "review_line": "{id} · {decision} · {counts}{note}",
        "counts": "{error} 必须改，{warning} 建议", "withheld": "意见待维护者确认后发布",
        "not_this_version": "（审的是旧版本）", "decides": "（决定当前阶段）",
        "decision": {"pass": "通过", "revise": "需返修", "infrastructure_failure": "未能完成", None: "—"},
        "next_line": "下一步：{text}",
        "hint_run": "从干净、已推送的 checkout 重跑并上传（SKILL.md 第 3 节），然后：{prog} review {task}",
        "hint_package": "按上面的原因补齐后推送；格式检查会在 PR 上自动重跑。",
        "hint_revise": "看意见：{prog} show {task}；改完推送、重跑并上传，再 {prog} review {task}。对某条有异议就在 PR 里回复。",
        "queued_where": "前面还有 {ahead} 个排队，运行中 {running}/{max}",
        "running_for": "已开始 {age}",
        "no_requests": "这个领域还没有审核申请。",
        "login_needs_domain": "要登录哪个领域：{prog} login <domain> --url <地址>",
        "fixed_note": "（按发现的 code 对比；审核方会逐条复查上一轮，没再报的通常是已改好，但请以本轮摘要为准）",
        "not_ready": "{task} 现在还不能审核：", "p_package_format": "格式检查{state}（{source}）",
        "p_format_unrun": "未运行", "p_format_failed": "未通过",
        "p_format_billing": "没能运行：GitHub Actions 额度用完或付款失败，不是任务的问题，等维护者处理后会重跑",
        "p_format_absent": "没能运行：GitHub 没有为这次提交运行检查，不是任务的问题",
        "p_package_assets": "HF 上缺素材：{roots} → orbit assets push <task 路径>，再 orbit assets status 应为 clean",
        "p_package_blocked": "task.toml 写着 blocked = true（{reason}）；解除后删掉 blocked 和 blocked_reason",
        "p_package_legacy": "仍是旧格式 task.yaml，按 task-authoring.md 改成 task.toml",
        "p_no_current_run": "这个版本（代码 {code} + 素材 {material}）还没有可用的运行记录",
        "p_no_pull": "这个任务既没有打开的 PR，也不在 main 上", "p_not_a_submission": "这不是一个任务提交（{state}）",
        "p_version_changed": "排队期间任务变了（现在 head {head}），请重新申请", "p_task_gone": "任务已不存在",
        "plan_head": "{task} · {pr} · 第 {round} 轮", "plan_runs": "运行记录  {n} 条：{list}",
        "plan_prev": "上一轮    {id}（{decision}）：{counts}，审核方会逐条复查", "plan_queue": "队列      运行中 {running}/{max}",
        "plan_post": "结果会以「ALE 自动审核」评论发到 PR #{n}，并存到 HF 的 -reviews 数据集。",
        "plan_nopost": "这个任务没有打开的 PR：结果只能用 show 查看。",
        "confirm": "确认提交审核？[y/N] ", "cancelled": "已取消，没有提交。",
        "queued": "已排队：{id}（前面还有 {ahead} 个）。一般 10–30 分钟。\n  {prog} show {id} --wait",
        "already_queued": "这个任务已有审核在队列里：{id}（{status}）。\n  {prog} show {id} --wait",
        "already_reviewed": "这个版本已经审过，不会重复审核。结果如下：",
        "rounds_used": "这个任务已经审了 {used} 轮（上限 {max}），之后由维护者处理。",
        "domain_daily_limit": "领域今天的审核申请已达上限（{used}/{max}），明天再试。",
        "req_status": {"queued": "排队中", "running": "审核中", "reviewed": "已完成", "failed": "失败", "not_ready": "未开始（不满足条件）"},
        "req_line": "{id} · {task} · {status} · 申请于 {at}",
        "waiting": "等待中… {status}，已等 {mins} 分钟", "failed": "审核失败：{error}\n可以重新申请；同一问题反复出现请联系维护者。",
        "show_head": "第 {round} 轮 · {commit} · {decision} · {counts}", "posted": "已发到 PR：{url}",
        "stored": "记录：{url}", "cmp": {"fixed": "这轮未再报", "open": "仍存在", "new": "新发现"},
        "severity": {"error": "必须改", "warning": "建议"}, "summary": "摘要", "findings": "发现",
        "history_v": "{mark} 版本 代码 {code} + 素材 {material}{current}", "history_current": "（当前）",
        "history_runs": "    运行 {list}", "history_review": "    审核 {line}",
        "check_code_same": "代码      本地 HEAD 的任务树 {local} = 服务器看到的 {remote} ✓",
        "check_code_diff": "代码      本地 HEAD 的任务树 {local} ≠ 服务器看到的 {remote} → git push",
        "check_dirty": "          未提交的改动：{files} → 先提交", "check_no_repo": "{dir} 不是 ale-tasks-<domain> 的 git 仓库",
        "check_no_path": "本地 HEAD 里没有 {task}",
        "check_material": "素材      本工具不比较素材：运行 orbit assets status {task}，应为 clean",
        "check_runs": "运行记录  服务器上本版本可用 {n} 条",
        "err": {"sign_in": "登录已失效：{prog} login {domain}", "wrong_password": "密码不对。",
                "too_many_attempts": "尝试次数过多，15 分钟后再试。", "other_domain": "这个令牌属于 {token_domain}，不是 {domain}。",
                "no_task": "{domain} 里没有 {task}。", "no_domain": "没有领域 {domain}。",
                "sync_failed": "服务器同步 GitHub/HF 失败，稍后再试。", "server_error": "服务器出错了，稍后再试。",
                "nothing_to_show": "{task} 还没有审核或申请。", "unreachable": "连不上 {url}：{reason}",
                "bad_domain": "领域名不对。"},
        "ago": {"s": "{n} 秒前", "m": "{n} 分钟前", "h": "{n} 小时前", "d": "{n} 天前"},
        "syncing": "正在和 GitHub / Hugging Face 同步…",
        "no_url": "还不知道服务器地址：{prog} login <domain> --url <地址>（地址和密码由领域负责人给）",
        "bad_url": "服务器地址要以 https:// 开头。",
    },
    "en": {
        "stage": {"prepare": "1 Complete", "run": "2 Run", "review": "3 Review", "revise": "4 Revise", "passed": "5 Passed", "na": "—"},
        "stage_head": "  1 Complete   2 Run   3 Review   4 Revise   5 Passed",
        "stuck": {"format": "format check", "assets": "material missing on the Hub", "blocked": "declared blocked",
                  "legacy": "old task.yaml"},
        "next": {
            "complete_package": "complete the package: {stuck}", "upload_run": "run this version and upload the records",
            "ask_review": "ready: review {task}", "in_review": "under review ({request})",
            "revise": "revise (errors {error}, warnings {warning})", "await_merge": "waiting for the maintainer to merge",
            "none": "—"},
        "password": "Password for domain {domain}: ", "signed_in": "Signed in to {domain} until {until}. Token saved to {path} (only you can read it).",
        "owner_scope": " (owner password: every domain is visible)",
        "signed_out": "Signed out of {domain}.", "not_signed": "Not signed in to {domain}: {prog} login {domain}",
        "lang_set": "Language set to English.", "need_domain": "Which domain? Add --domain <domain>, or log in first.",
        "checked": "{domain} · data from {age} · GitHub {repo} · Hub {assets}",
        "queue": "review queue: {running}/{max} running",
        "cols": ("TASK", "STAGE", "NEXT", "PR", "UPDATED"),
        "no_tasks": "No Tasks in this domain yet.", "mine_unknown": "--mine needs gh signed in (gh auth status).",
        "pr": "PR #{n} ({author})", "no_pr": "no open pull request", "on_main": "on main",
        "version": "code tree {code} + material tree {material}",
        "s1": "1 Package", "s2": "2 Run", "s3": "3 Review",
        "format_line": "format check  {state} ({source})", "format_none": "format check  no result yet",
        "via_console": "; GitHub did not run it, the console did",
        "assets_line": "material      {roots}", "assets_missing": "{root} missing", "blocked_line": "task.toml says blocked = true: {reason}",
        "legacy_line": "still the old task.yaml format",
        "runs_ok": "{n} usable run records of this version: {list}", "runs_none": "no usable run record of this version",
        "runs_bad": "incomplete records of this version: {list}", "runs_other": "older version {version}: {n} episodes ({runs}); {differs} changed since",
        "differs": {"code": "code", "material": "material"},
        "problem": {"no_result": "no result.json", "no_lock": "no lock.json", "no_verification": "no verification.json",
                    "no_reward": "no reward"},
        "rounds": "{used} rounds so far", "review_line": "{id} · {decision} · {counts}{note}",
        "counts": "errors {error}, warnings {warning}", "withheld": "findings published once the maintainer confirms them",
        "not_this_version": " (an older version)", "decides": " (decides the stage)",
        "decision": {"pass": "pass", "revise": "revise", "infrastructure_failure": "not completed", None: "—"},
        "next_line": "Next: {text}",
        "hint_run": "run it from a clean, pushed checkout and upload (SKILL.md section 3), then: {prog} review {task}",
        "hint_package": "fix the reasons above and push; the format check reruns on the pull request.",
        "hint_revise": "read the findings: {prog} show {task}; push the fix, rerun and upload, then {prog} review {task}. Disagree with one? Reply on the PR.",
        "queued_where": "{ahead} ahead in the queue, {running}/{max} running",
        "running_for": "started {age}",
        "no_requests": "No review requests in this domain yet.",
        "login_needs_domain": "Which domain? {prog} login <domain> --url <address>",
        "fixed_note": "(compared by finding code; the reviewer rechecks every finding of the previous round, so one not reported again is usually fixed, but the summary of this round decides)",
        "not_ready": "Cannot review {task} yet:", "p_package_format": "format check {state} ({source})",
        "p_format_unrun": "has not run", "p_format_failed": "failed",
        "p_format_billing": "could not run: the organization's GitHub Actions minutes or payment ran out; not a problem of the Task, it reruns once the maintainers fix it",
        "p_format_absent": "could not run: GitHub ran no check on this commit; not a problem of the Task",
        "p_package_assets": "material missing on the Hub: {roots} → orbit assets push <task path>, then orbit assets status must say clean",
        "p_package_blocked": "task.toml says blocked = true ({reason}); remove blocked and blocked_reason once unblocked",
        "p_package_legacy": "still the old task.yaml format; convert to task.toml (task-authoring.md)",
        "p_no_current_run": "no usable run record of this version (code {code} + material {material})",
        "p_no_pull": "the Task has no open pull request and is not on main", "p_not_a_submission": "not a Task submission ({state})",
        "p_version_changed": "the Task changed while queued (head is now {head}); ask again", "p_task_gone": "the Task no longer exists",
        "plan_head": "{task} · {pr} · round {round}", "plan_runs": "runs      {n}: {list}",
        "plan_prev": "previous  {id} ({decision}): {counts}; the reviewer checks each one again", "plan_queue": "queue     {running}/{max} running",
        "plan_post": "The result is posted to PR #{n} as an \"ALE 自动审核\" (automated review) comment and stored in the Hub -reviews dataset.",
        "plan_nopost": "The Task has no open pull request: read the result with show.",
        "confirm": "Queue this review? [y/N] ", "cancelled": "Cancelled; nothing was queued.",
        "queued": "Queued as {id} ({ahead} ahead). Usually 10–30 minutes.\n  {prog} show {id} --wait",
        "already_queued": "A review of this Task is already queued: {id} ({status}).\n  {prog} show {id} --wait",
        "already_reviewed": "This version was already reviewed; it is not reviewed twice. The result:",
        "rounds_used": "This Task had {used} reviews (the limit is {max}); a maintainer takes it from here.",
        "domain_daily_limit": "The domain reached today's review requests ({used}/{max}); try again tomorrow.",
        "req_status": {"queued": "queued", "running": "reviewing", "reviewed": "done", "failed": "failed", "not_ready": "not started (not ready)"},
        "req_line": "{id} · {task} · {status} · asked {at}",
        "waiting": "waiting… {status}, {mins} min so far", "failed": "The review failed: {error}\nAsk again; if it keeps failing, tell the maintainer.",
        "show_head": "round {round} · {commit} · {decision} · {counts}", "posted": "Posted to the PR: {url}",
        "stored": "Record: {url}", "cmp": {"fixed": "not reported again", "open": "still open", "new": "new"},
        "severity": {"error": "error", "warning": "warning"}, "summary": "Summary", "findings": "Findings",
        "history_v": "{mark} version code {code} + material {material}{current}", "history_current": " (current)",
        "history_runs": "    runs    {list}", "history_review": "    review  {line}",
        "check_code_same": "code      your HEAD's Task tree {local} = what the server sees {remote} ✓",
        "check_code_diff": "code      your HEAD's Task tree {local} ≠ what the server sees {remote} → git push",
        "check_dirty": "          uncommitted: {files} → commit first", "check_no_repo": "{dir} is not a git clone of ale-tasks-<domain>",
        "check_no_path": "{task} is not in your HEAD",
        "check_material": "material  not compared: run orbit assets status {task}; it must say clean",
        "check_runs": "runs      {n} usable records of this version on the server",
        "err": {"sign_in": "Signed out: {prog} login {domain}", "wrong_password": "Wrong password.",
                "too_many_attempts": "Too many attempts; try again in 15 minutes.",
                "other_domain": "This token is for {token_domain}, not {domain}.",
                "no_task": "{domain} has no {task}.", "no_domain": "There is no domain {domain}.",
                "sync_failed": "The server could not sync with GitHub/the Hub; try again later.",
                "server_error": "The server failed; try again later.", "nothing_to_show": "{task} has no review or request yet.",
                "unreachable": "Cannot reach {url}: {reason}", "bad_domain": "Not a domain name."},
        "ago": {"s": "{n} s ago", "m": "{n} min ago", "h": "{n} h ago", "d": "{n} d ago"},
        "syncing": "Syncing with GitHub / Hugging Face…",
        "no_url": "No server address yet: {prog} login <domain> --url <address> (your domain lead gives you the address and password)",
        "bad_url": "The server address must start with https://.",
    },
}
PROG = "python3 " + (sys.argv[0] if sys.argv and sys.argv[0].endswith(".py") else "ale_review.py")


class Done(Exception):
    def __init__(self, code, text=""):
        super().__init__(text)
        self.code, self.text = code, text


def read_json(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def write_private(path, doc):
    HOME.mkdir(parents=True, exist_ok=True)
    os.chmod(HOME, 0o700)
    temp = path.with_suffix(".tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as handle:
        json.dump(doc, handle, indent=1)
    temp.replace(path)


class Words:
    def __init__(self, lang):
        self.lang = lang
        self.table = TEXT[lang]
        color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
        self.c = (lambda code, s: f"\033[{code}m{s}\033[0m") if color else (lambda code, s: s)

    def __call__(self, key, **facts):
        value = self.table
        for part in key.split("."):
            value = value[part]
        return value.format(prog=PROG, **facts) if isinstance(value, str) else value

    def bold(self, s): return self.c("1", s)
    def dim(self, s): return self.c("2", s)
    def ok(self, s): return self.c("32", s)
    def bad(self, s): return self.c("31", s)
    def warn(self, s): return self.c("33", s)

    def ago(self, iso):
        if not iso:
            return "—"
        seconds = max(0, time.time() - parse_time(iso))
        for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
            if seconds >= size:
                return self(f"ago.{unit}", n=int(seconds // size))
        return self("ago.s", n=int(seconds))

    def counts(self, c):
        return self("withheld") if c is None else self("counts", **c)


def parse_time(iso):
    from datetime import datetime
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def short(value, n=8):
    return (value or "—")[:n]


def task_name(value):
    """tasks/<path> from a name, a tasks/ path or a folder path."""
    value = value.strip().rstrip("/")
    if "/tasks/" in value or value.startswith("tasks/") or value.startswith("./tasks/"):
        return "tasks/" + value.split("tasks/", 1)[1]
    return "tasks/" + value


# ---- server --------------------------------------------------------------------------------
class Client:
    def __init__(self, args, words):
        self.args, self.w = args, words
        self.url = (args.url or os.environ.get("ALE_REVIEW_URL") or read_json(CONFIG, {}).get("url") or "").rstrip("/")
        if not self.url:
            raise Done(EXIT["other"], words("no_url"))
        if not self.url.startswith("https://") and not self.url.startswith("http://127.0.0.1"):
            raise Done(EXIT["other"], words("bad_url"))

    def call(self, method, path, domain, query=None, body=None, token=True, slow=False):
        headers = {"Accept": "application/json", "User-Agent": "ale-review-cli/1"}
        if token:
            saved = read_json(TOKENS, {}).get(domain)
            if not saved or saved["expires"] <= time.time():
                raise Done(EXIT["auth"], self.w("not_signed", domain=domain))
            headers["Authorization"] = f"Bearer {saved['token']}"
        url = f"{self.url}{path}"
        if query is not None:
            url += "?" + urllib.parse.urlencode({"domain": domain, **query})
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if slow and sys.stderr.isatty() and not self.args.json:
            print(self.w.dim(self.w("syncing")), file=sys.stderr)
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=1800) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            try:
                doc = json.loads(error.read())
            except ValueError:
                doc = {"error": "server_error"}
            doc["_status"] = error.code
            return doc
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise Done(EXIT["server"], self.w("err.unreachable", url=self.url, reason=getattr(error, "reason", error)))


def fail(words, doc, domain, task=None):
    """Turn an error answer into an exit."""
    code, status = doc.get("error"), doc.get("_status", 500)
    facts = {k: v for k, v in doc.items() if isinstance(v, (str, int))}
    facts.update(domain=domain, task=task or doc.get("task") or "")
    try:
        text = words(f"err.{code}", **facts)
    except (KeyError, IndexError):
        text = f"{code} ({status})"
    exit_code = EXIT["auth"] if status in (401, 403) else EXIT["limit"] if status == 429 else \
        EXIT["server"] if status >= 500 else EXIT["other"]
    raise Done(exit_code, text)


def pick_domain(args, words):
    if args.domain:
        return args.domain
    if os.environ.get("ALE_REVIEW_DOMAIN"):
        return os.environ["ALE_REVIEW_DOMAIN"]
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        top = ""
    match = re.match(r"ale-tasks-([a-z0-9-]+)$", Path(top).name) if top else None
    if match:
        return match.group(1)
    tokens = read_json(TOKENS, {})
    live = [d for d, t in tokens.items() if t["expires"] > time.time()]
    if len(live) == 1:
        return live[0]
    raise Done(EXIT["other"], words("need_domain"))


def emit(args, doc):
    if args.json:
        print(json.dumps(doc, ensure_ascii=False, indent=1))
        return True
    return False


# ---- commands ------------------------------------------------------------------------------
def login(args, w, client):
    domain = args.target or args.domain
    if not domain:
        raise Done(EXIT["other"], w("login_needs_domain"))
    password = os.environ.get("ALE_REVIEW_PASSWORD") or getpass.getpass(w("password", domain=domain))
    doc = client.call("POST", "/api/v1/login", domain, body={"domain": domain, "password": password}, token=False)
    if "error" in doc:
        fail(w, doc, domain)
    tokens = read_json(TOKENS, {})
    tokens[domain] = {"token": doc["token"], "expires": doc["expires"], "scope": doc["scope"]}
    write_private(TOKENS, tokens)
    if args.url:
        config = read_json(CONFIG, {})
        config["url"] = client.url
        write_private(CONFIG, config)
    until = time.strftime("%Y-%m-%d", time.localtime(doc["expires"]))
    print(w("signed_in", domain=domain, until=until, path=TOKENS) + (w("owner_scope") if doc["scope"] == "owner" else ""))


def logout(args, w, client):
    tokens = read_json(TOKENS, {})
    names = [args.target] if args.target else list(tokens)
    for name in names:
        if tokens.pop(name, None):
            print(w("signed_out", domain=name))
    write_private(TOKENS, tokens)


def lang(args, w, client):
    config = read_json(CONFIG, {})
    config["lang"] = args.target
    write_private(CONFIG, config)
    print(Words(args.target)("lang_set"))


def gh_login():
    try:
        done = subprocess.run(["gh", "api", "user", "-q", ".login"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() or None


def next_text(w, step, task):
    code = step["code"]
    if code == "complete_package":
        return w("next.complete_package", stuck="、".join(w(f"stuck.{k}") for k in step.get("stuck") or []) if w.lang == "zh"
                 else ", ".join(w(f"stuck.{k}") for k in step.get("stuck") or []))
    if code == "revise":
        counts = step.get("counts") or {"error": "?", "warning": "?"}
        return w("next.revise", **counts)
    return w(f"next.{code}", task=task.removeprefix("tasks/"), request=step.get("request", ""))


def stage_cell(w, stage):
    text = w(f"stage.{stage}")
    return {"prepare": w.warn, "run": w.warn, "review": w.bold, "revise": w.bad, "passed": w.ok}.get(stage, str)(text)


def width(text):
    """Terminal columns of a string (wide CJK characters count twice)."""
    import unicodedata
    plain = re.sub(r"\033\[[0-9;]*m", "", text)
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in plain)


def pad(text, size):
    return text + " " * max(0, size - width(text))


def clip(text, size):
    out = ""
    for ch in text:
        if width(out + ch) > size - 1:
            return out + "…"
        out += ch
    return out


def summary(args, w, client):
    domain = pick_domain(args, w)
    doc = client.call("GET", "/api/v1/summary", domain, {"fresh": "1" if args.fresh else ""}, slow=True)
    if "error" in doc:
        fail(w, doc, domain)
    rows = doc["tasks"]
    if args.mine:
        me = gh_login()
        if not me:
            raise Done(EXIT["other"], w("mine_unknown"))
        rows = [r for r in rows if r["author"] == me]
        doc["tasks"] = rows
    if emit(args, doc):
        return
    print(w.bold(w("checked", domain=domain, age=w.ago(doc["as_of"]), repo=doc["repo"], assets=doc["assets"] or "—")))
    print()
    print(w.dim(w("stage_head")))
    counts = [doc["stages"].get(s, 0) for s in ("prepare", "run", "review", "revise", "passed")]
    head, line = w("stage_head"), ""
    for digit, n in zip("12345", counts):
        line = pad(line, width(head[:head.index(digit + " ")]) + 2) + str(n)
    print(line)
    print()
    if not rows:
        print(w("no_tasks"))
        return
    cols = w("cols")
    names = [r["task"].removeprefix("tasks/") for r in rows]
    first = min(max(width(n) for n in names + [cols[0]]) + 2, 44)
    print(w.dim(pad(cols[0], first) + pad(cols[1], 12) + pad(cols[2], 44) + pad(cols[3], 7) + cols[4]))
    for name, r in zip(names, rows):
        print(pad(clip(name, first) if width(name) >= first else name, first) + pad(stage_cell(w, r["stage"]), 12)
              + pad(clip(next_text(w, r["next"], r["task"]), 43), 44) + pad(f"#{r['pull']}" if r["pull"] else "—", 7)
              + w.ago(r["updated_at"]))
    print()
    print(w.dim(w("queue", **doc["queue"])))


def mark(w, good):
    return w.ok("✓") if good is True else w.bad("✗") if good is False else w.dim("·")


def episode_list(w, episodes):
    out = []
    for e in episodes[:6]:
        reward = (e.get("rewards") or {}).get("reward")
        problem = e.get("problem")
        out.append(f"{e['run_id']}/{e.get('model') or '?'}" + (f" {reward}" if reward is not None else "")
                   + (f" [{w(f'problem.{problem}')}]" if problem else ""))
    return ", ".join(out) + (" …" if len(episodes) > 6 else "")


def other_lines(w, others):
    sep = "、" if w.lang == "zh" else " and "
    return [w("runs_other", version=short((v.get("version") or "").removeprefix("sha256:"), 8), n=v["episodes"],
              runs=", ".join(v["runs"][:4]), differs=sep.join(w(f"differs.{d}") for d in v["differs"]) or "?")
            for v in others[:3]]


def status(args, w, client):
    domain, task = pick_domain(args, w), task_name(args.target)
    doc = client.call("GET", "/api/v1/status", domain, {"task": task, "fresh": "1" if args.fresh else ""}, slow=True)
    if "error" in doc:
        fail(w, doc, domain, task)
    if emit(args, doc):
        return
    pull = doc["pull"]
    where = w("pr", n=pull["number"], author=pull["author"]) if pull else (w("on_main") if doc["on_main"] else w("no_pr"))
    print(w.bold(f"{doc['task']} · {where} · {stage_cell(w, doc['stage'])}"))
    print(w.dim(w("version", code=short(doc["code_tree"]), material=short(doc["material_tree"]))
                + f" · {w.ago(doc['as_of'])}"))
    print()
    p = doc["package"]
    print(f" {mark(w, not p['stuck'])} {w('s1')}")
    f = p["format"]
    source = (f["source"] or "—") + (w("via_console") if f.get("via") == "console" else "")
    print("     " + (w("format_line", state=f["state"], source=source) if f["state"] else w("format_none")))
    for problem in f["problems"][:5]:
        print("       " + w.dim(str(problem)[:160]))
    roots = [f"{root} {p['assets']['present'].get(root, 0)}" if p["assets"]["present"].get(root) else
             w.bad(w("assets_missing", root=root)) for root in p["assets"]["required"]]
    print("     " + w("assets_line", roots=" · ".join(roots) or "—"))
    if p["blocked"]:
        print("     " + w.bad(w("blocked_line", reason=p["blocked"])))
    if p["legacy"]:
        print("     " + w.bad(w("legacy_line")))
    runs = doc["runs"]
    print(f" {mark(w, bool(runs['current']))} {w('s2')}")
    print("     " + (w("runs_ok", n=len(runs["current"]), list=episode_list(w, runs["current"])) if runs["current"]
                     else w("runs_none")))
    if runs["unusable"]:
        print("     " + w.warn(w("runs_bad", list=episode_list(w, runs["unusable"]))))
    for line in other_lines(w, runs["other_versions"]):
        print("     " + w.dim(line))
    decided = doc["stage"] in ("passed", "revise")
    print(f" {mark(w, True if doc['stage'] == 'passed' else False if doc['stage'] == 'revise' else None)} {w('s3')}"
          f"  {w.dim(w('rounds', **doc['rounds']))}")
    for r in doc["reviews"][:4]:
        note = w("decides") if r["id"] == doc["stage_review"] else ("" if decided else w("not_this_version"))
        print("     " + w("review_line", id=r["id"], decision=w(f"decision.{r['decision']}") if r["decision"] in
                                 ("pass", "revise", "infrastructure_failure") else r["status"], counts=w.counts(r["counts"]), note=note))
    if doc["request"]:
        print("     " + w.warn(w("req_line", id=doc["request"]["id"], task=doc["task"],
                                 status=w(f"req_status.{doc['request']['status']}"), at=doc["request"]["requested_at"])))
    print()
    print(w.bold(w("next_line", text=next_text(w, doc["next"], doc["task"]))))
    if doc["next"]["code"] == "upload_run":
        print("  " + w("hint_run", task=doc["task"].removeprefix("tasks/")))
    elif doc["next"]["code"] == "complete_package":
        print("  " + w("hint_package"))
    elif doc["next"]["code"] == "revise":
        print("  " + w("hint_revise", task=doc["task"].removeprefix("tasks/")))


def problem_lines(w, problems):
    lines = []
    for p in problems:
        code, facts = p["code"], p.get("facts")
        if code == "package_format":
            state = w("p_format_unrun") if not (facts or {}).get("state") else \
                (w("p_format_billing") if (facts or {}).get("reason") == "github_billing" else w("p_format_absent")) \
                if (facts or {}).get("state") == "not_run" else w("p_format_failed")
            lines.append(w("p_package_format", state=state, source=((facts or {}).get("source") or "—")
                           + (w("via_console") if (facts or {}).get("via") == "console" else "")))
            lines += ["    " + str(x)[:160] for x in (facts or {}).get("problems", [])[:5]]
        elif code == "package_assets":
            missing = [r for r in facts["required"] if not facts["present"].get(r)]
            lines.append(w("p_package_assets", roots=", ".join(f"{r}/assets" for r in missing)))
        elif code == "package_blocked":
            lines.append(w("p_package_blocked", reason=facts or "—"))
        elif code == "no_current_run":
            lines.append(w("p_no_current_run", code=short(p.get("code_tree")), material=short(p.get("material_tree"))))
            if p.get("unusable"):
                lines.append("    " + w("runs_bad", list=episode_list(w, p["unusable"])))
            lines += ["    " + line for line in other_lines(w, p.get("other_versions") or [])]
        elif code == "version_changed":
            lines.append(w("p_version_changed", head=short((p.get("now") or {}).get("head"))))
        elif code == "not_a_submission":
            lines.append(w("p_not_a_submission", state=p.get("state")))
        else:
            try:
                lines.append(w(f"p_{code}"))
            except KeyError:
                lines.append(code)
    return lines


def print_review(w, out):
    review, request = out.get("review"), out.get("request")
    if request:
        print(w("req_line", id=request["id"], task=out["task"], status=w(f"req_status.{request['status']}"),
                at=request["requested_at"]))
        if request["status"] == "queued" and "ahead" in request:
            print("  " + w.dim(w("queued_where", ahead=request["ahead"], **request["queue"])))
        if request["status"] == "running" and request.get("started_at"):
            print("  " + w.dim(w("running_for", age=w.ago(request["started_at"]))))
        if request["status"] == "not_ready":
            for line in problem_lines(w, request.get("problems") or []):
                print("  " + (" " * 2 + line if line.startswith(" ") else w.bad("✗ ") + line))
        if request["status"] == "failed":
            print(w.bad(w("failed", error=(request.get("error") or "")[-300:])))
    if not review:
        return
    decision = w(f"decision.{review['decision']}") if review["decision"] else review["status"]
    paint = w.ok if review["decision"] == "pass" else w.bad
    print(w.bold(w("show_head", round=out.get("round") or (request or {}).get("round") or "?", commit=short(review["commit"]),
                   decision=paint(decision), counts=w.counts(review["counts"]))))
    if out.get("compare"):
        if out["compare"]["fixed"]:
            print("  " + w.dim(w("fixed_note")))
        for kind in ("fixed", "open", "new"):
            for item in out["compare"][kind]:
                print(f"  {pad(w(f'cmp.{kind}'), 10)} {item['code']} ({w('severity.' + item['severity'])})")
    if review.get("summary"):
        print()
        print(w.bold(w("summary")))
        print("  " + review["summary"])
    findings = review.get("findings") or []
    if findings:
        print()
        print(w.bold(w("findings")))
        for i, f in enumerate(findings, 1):
            tag = w.bad if f["severity"] == "error" else w.warn
            print(f"  {i}. {tag(w('severity.' + f['severity']))} {f['summary']}  {w.dim(f['code'])}")
    print()
    if review.get("feedback_url"):
        print(w("posted", url=review["feedback_url"]))
    if review.get("stored"):
        print(w.dim(w("stored", url=review["stored"])))


def review(args, w, client):
    domain, task = pick_domain(args, w), task_name(args.target)
    body = {"domain": domain, "task": task, "confirm": False, "requested_by": gh_login() or os.environ.get("USER", "")}
    doc = client.call("POST", "/api/v1/review", domain, body=body, slow=True)
    if doc.get("error") == "not_ready":
        if emit(args, doc):
            raise Done(EXIT["not_ready"])
        print(w.bold(w("not_ready", task=task)))
        for line in problem_lines(w, [dict(p, code_tree=doc.get("code_tree"), material_tree=doc.get("material_tree"))
                                      for p in doc["problems"]]):
            print("  " + (" " * 2 + line if line.startswith(" ") else w.bad("✗ ") + line))
        print()
        print("  " + (w("hint_run", task=task.removeprefix("tasks/")) if any(p["code"] == "no_current_run" for p in doc["problems"])
                      else w("hint_package")))
        raise Done(EXIT["not_ready"])
    if doc.get("error") == "already_queued":
        if not emit(args, doc):
            print(w("already_queued", id=doc["request"]["id"], status=w(f"req_status.{doc['request']['status']}")))
        return
    if doc.get("error") == "already_reviewed":
        if not emit(args, doc):
            print(w("already_reviewed"))
            print_review(w, {"task": task, "review": doc["review"], "round": doc.get("round")})
        return
    if doc.get("error") in ("rounds_used", "domain_daily_limit"):
        if not emit(args, doc):
            print(w.bad(w(doc["error"], used=doc["used"], max=doc["max"])))
        raise Done(EXIT["limit"])
    if "error" in doc:
        fail(w, doc, domain, task)
    plan = doc["plan"]
    if not args.json:
        pull = plan["pull"]
        where = w("pr", n=pull["number"], author=pull["author"]) if pull else w("on_main")
        print(w.bold(w("plan_head", task=plan["task"], pr=where, round=plan["round"], max=plan["max_rounds"])))
        print(w("plan_runs", n=len(plan["runs"]), list=episode_list(w, plan["runs"])))
        if plan["previous"]:
            prev = plan["previous"]
            print(w("plan_prev", id=prev["id"], decision=w(f"decision.{prev['decision']}"), counts=w.counts(prev["counts"])))
        print(w("plan_queue", **plan["queue"]))
        print(w.dim(w("plan_post", n=pull["number"]) if pull else w("plan_nopost")))
    if not args.yes:
        if not sys.stdin.isatty():
            raise Done(EXIT["other"], w("cancelled") + " (--yes)")
        if input(w("confirm")).strip().lower() not in ("y", "yes", "是"):
            print(w("cancelled"))
            return
    body["confirm"] = True
    doc = client.call("POST", "/api/v1/review", domain, body=body, slow=True)
    if "error" in doc:
        if doc["error"] == "already_queued":
            print(w("already_queued", id=doc["request"]["id"], status=w(f"req_status.{doc['request']['status']}")))
            return
        fail(w, doc, domain, task)
    if not emit(args, doc):
        print(w.ok(w("queued", id=doc["id"], ahead=doc["ahead"])))


def show(args, w, client):
    domain = pick_domain(args, w)
    ident = args.target if re.match(r"^\d{8}-[0-9a-f]{6}$|^\d{8}-[0-9a-f]{8}-\d+$", args.target) else task_name(args.target)
    started = time.time()
    while True:
        doc = client.call("GET", "/api/v1/show", domain, {"id": ident})
        if "error" in doc:
            fail(w, doc, domain, ident)
        request = doc.get("request")
        if not args.wait or not request or request["status"] not in ("queued", "running"):
            break
        if sys.stderr.isatty():
            print("\r" + w.dim(w("waiting", status=w(f"req_status.{request['status']}"), mins=int((time.time() - started) // 60))),
                  end="", file=sys.stderr, flush=True)
        time.sleep(WAIT_SECONDS)
    if args.wait and sys.stderr.isatty():
        print(file=sys.stderr)
    if emit(args, doc):
        return
    print_review(w, doc)
    if request and request["status"] == "failed":
        raise Done(EXIT["server"])
    if request and request["status"] == "not_ready":
        raise Done(EXIT["not_ready"])


def history(args, w, client):
    domain, task = pick_domain(args, w), task_name(args.target)
    doc = client.call("GET", "/api/v1/history", domain, {"task": task})
    if "error" in doc:
        fail(w, doc, domain, task)
    if emit(args, doc):
        return
    print(w.bold(doc["task"]))
    for v in doc["versions"]:
        print(w("history_v", mark=w.ok("●") if v["current"] else w.dim("○"), code=short(v["code_tree"]),
                material=short(v["material_tree"]), current=w("history_current") if v["current"] else ""))
        if v["episodes"]:
            print(w("history_runs", list=episode_list(w, v["episodes"])))
        for r in v["reviews"]:
            print(w("history_review", line=w("review_line", id=r["id"], decision=w(f"decision.{r['decision']}")
                                             if r["decision"] else r["status"], counts=w.counts(r["counts"]), note="")))


def requests(args, w, client):
    domain = pick_domain(args, w)
    doc = client.call("GET", "/api/v1/requests", domain, {})
    if "error" in doc:
        fail(w, doc, domain)
    if emit(args, doc):
        return
    if not doc["requests"]:
        print(w("no_requests"))
    for r in doc["requests"]:
        line = w("req_line", id=r["id"], task=r["path"], status=w(f"req_status.{r['status']}"), at=r["requested_at"])
        decision = r.get("decision")
        print(line + (" · " + w(f"decision.{decision}") if decision else ""))
    print(w.dim(w("queue", **doc["queue"])))


def check(args, w, client):
    domain, task = pick_domain(args, w), task_name(args.target)
    repo = Path(args.repo_dir or ".").resolve()
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, timeout=30)
    top = git("rev-parse", "--show-toplevel").stdout.strip()
    if not top:
        raise Done(EXIT["other"], w("check_no_repo", dir=repo))
    found = git("rev-parse", "--verify", "--quiet", f"HEAD:{task}")
    local = found.stdout.strip() if found.returncode == 0 else ""
    if not local:
        raise Done(EXIT["other"], w("check_no_path", task=task))
    dirty = [line[3:] for line in git("status", "--porcelain", "--", task).stdout.splitlines()]
    doc = client.call("GET", "/api/v1/status", domain, {"task": task}, slow=True)
    if "error" in doc:
        fail(w, doc, domain, task)
    if emit(args, {"local_tree": local, "dirty": dirty, "server": doc}):
        return
    same = local == doc["code_tree"]
    print((w.ok if same else w.bad)(w("check_code_same" if same else "check_code_diff", local=short(local), remote=short(doc["code_tree"]))))
    if dirty:
        print(w.warn(w("check_dirty", files=", ".join(d.removeprefix(task + "/") for d in dirty[:8]))))
    print(w.dim(w("check_material", task=task)))
    print(w("check_runs", n=len(doc["runs"]["current"])))
    if not same or dirty:
        raise Done(EXIT["not_ready"])


COMMANDS = {"login": login, "logout": logout, "lang": lang, "summary": summary, "status": status, "check": check,
            "review": review, "show": show, "history": history, "requests": requests}


def main():
    parser = argparse.ArgumentParser(prog="ale_review.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("target", nargs="?", help="domain (login/logout), zh|en (lang), Task or request id")
    parser.add_argument("--domain")
    parser.add_argument("--lang", choices=("zh", "en"))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--url", help="server address from your domain lead (login keeps it; or ALE_REVIEW_URL)")
    parser.add_argument("--mine", action="store_true", help="summary: only your pull requests (gh login)")
    parser.add_argument("--fresh", action="store_true", help="summary/status: sync now even if checked a minute ago")
    parser.add_argument("--yes", "-y", action="store_true", help="review: do not ask for confirmation")
    parser.add_argument("--wait", action="store_true", help="show: wait until the review is done")
    parser.add_argument("--repo-dir", help="check: your clone of ale-tasks-<domain> (default: here)")
    args = parser.parse_args()
    language = args.lang or os.environ.get("ALE_REVIEW_LANG") or read_json(CONFIG, {}).get("lang") or \
        ("zh" if os.environ.get("LANG", "").startswith("zh") else "en")
    words = Words(language if language in TEXT else "en")
    if args.command in ("status", "check", "review", "show", "history") and not args.target:
        parser.error(f"{args.command} needs a Task")
    if args.command == "lang" and args.target not in TEXT:
        parser.error("lang zh|en")
    try:
        if args.command == "login" and not (args.target or args.domain):
            raise Done(EXIT["other"], words("login_needs_domain"))
        COMMANDS[args.command](args, words, None if args.command in ("lang", "logout") else Client(args, words))
    except Done as done:
        if done.text:
            print(done.text, file=sys.stderr)
        return done.code
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
