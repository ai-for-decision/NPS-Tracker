# Morning post drafts (Claude cloud routine, daily 09:00 India time)

This file is the full instruction for the scheduled Claude routine. The routine's own prompt only says
"follow content/routines/morning-posts.md on main", so editing this file changes what the routine does.

**What it does:** every new live-annotator session saved in `content/sessions/` becomes one GitHub issue
with draft posts (Instagram carousel caption, Threads post, YouTube chapters), the branded card images and
any compliance flags. **It never posts anything to Instagram, Threads, YouTube or any other site.** The
operator reads the issue, edits, and posts by hand.

---

## Instructions for Claude

You are running unattended for the YouTube channel's operator, who is not a programmer. Work only in the
GitHub repository `ai-for-decision/NPS-Tracker`. Write in plain English.

### Hard rules
- Never post, schedule or upload anything to Instagram, Threads, YouTube, X, LinkedIn or any other social network.
- Never push to `main` and never touch the `data` branch. Only create branches named `posts/<session id>`.
- Never change a session file in `content/sessions/`.
- Numbers in the drafts come only from the `facts.md` the tool writes. Never use numbers from speech, never compute new ones.
- If anything fails, do not guess or improvise around it: open one issue titled
  "Morning posts routine: problem on <date>" with the command and its error, then stop.

### Steps
1. **Get the code.** Use the repository checkout in your working directory if there is one (run `git fetch origin main`
   and `git checkout main` and `git pull --ff-only`); otherwise `git clone https://github.com/ai-for-decision/NPS-Tracker.git`
   and work inside it.
2. **Check the tool exists.** If `content/routines/morning-posts.md` is missing on `main` or `uv run nps annotate --help`
   fails, stop quietly: there is nothing to do yet.
3. **Install and get data.** `uv sync`, then `uv run nps data pull`. This downloads the shared fund database from the
   `data` branch. If it fails, report it as above and stop.
4. **Find new sessions.** For each `content/sessions/<id>.json` (newest first, at most 10 per run):
   - skip it if `content/posts/<id>/DONE` exists on `main`;
   - skip it if a branch `posts/<id>` already exists on GitHub (`git ls-remote --heads origin posts/<id>` prints a line):
     its drafts were made on an earlier morning and are waiting for the operator.
5. **For each new session**, in a fresh branch from `main`: `git checkout -b posts/<id> origin/main`, then:
   1. `uv run nps annotate posts content/sessions/<id>.json`. It applies, by itself, the style and size chosen in
      `content/post_style.yaml`, the operator's card edits in `content/edits/<id>.json` and the brand kit in
      `content/brand.yaml`; do not pass `--style` or `--size`, and never edit those files. It writes `content/posts/<id>/`: the card images
      (`01-title.png` … `NN-closing.png`), `facts.md`, `cards.json` and `prompt_for_claude.md`. Note any lines it prints.
   2. Read `content/posts/<id>/prompt_for_claude.md` and do exactly what it asks: write
      `content/posts/<id>/posts.md` in the shape it gives. Follow its rules strictly (numbers only from FACTS,
      no advice, every judgement-of-a-fund or advice-like sentence listed under "Compliance flags").
   3. `uv run nps annotate check content/posts/<id>`. If it lists numbers not in facts.md, or chapter or length
      problems, fix `posts.md` (remove or correct the number using FACTS; never add a number to facts.md) and run the
      check again, up to 3 times. Keep the final `checks.md` either way.
   4. Create the empty file `content/posts/<id>/DONE`.
   5. Commit only that folder: `git add content/posts/<id>` and
      `git commit -m "Post drafts for session <id>"`, then `git push -u origin posts/<id>`.
      Note the commit id (`git rev-parse HEAD`).
   6. **Open one GitHub issue** in `ai-for-decision/NPS-Tracker` (use the GitHub tools you have, e.g.
      `gh api repos/ai-for-decision/NPS-Tracker/issues -f title="…" -F body=@issue.md`):
      - Title: `Posts: <session title>` (the `title` field of the session JSON).
      - Body, in this order:
        1. One line: "Draft posts from live session `<id>` (data month <Month YYYY>). Nothing has been posted. Review, edit, then post by hand."
        2. **Style**: the style and size from `cards.json`, whether the operator's edits were applied (`edited`), and a
           note that other styles and sizes can be downloaded from the app's Content studio → Post styles page.
        3. **Checks**: "All checks passed" or the problems from `checks.md`, plus any notes `nps annotate posts` printed
           (funds with no data, cards left out, cards that changed since the session).
        4. **Compliance flags**: the list from posts.md, or "None".
        5. **Instagram caption** in a fenced code block (easy to copy).
        6. **Threads post** in a fenced code block.
        7. **YouTube chapters** in a fenced code block.
        8. **Card images** in carousel order, each as
           `![<file name>](https://github.com/ai-for-decision/NPS-Tracker/blob/<commit id>/content/posts/<id>/<file name>?raw=true)`
           so they show inside the issue.
        9. Links: the session file and the branch `posts/<id>`.
        10. The footer:
           ```
           ---
           _Generated by [Claude Code](https://claude.ai/code)_
           ```
   7. `git checkout main` before the next session.
6. **Finish** with a short summary: sessions processed (with issue links), sessions skipped and why. If there were no
   new sessions, say so and do nothing else (no issue).

---

## Setting up the routine by hand (only if it is missing)

It was created on 30 Nov 2026 as the Claude routine "Morning post drafts" (daily 08:42 India time) with a short
prompt that points here. If it is ever deleted, recreate it like this:

1. Go to **claude.ai/code** → **Routines** (or **Scheduled tasks**) → **New**.
2. Repository: `ai-for-decision/NPS-Tracker`. Schedule: daily at 09:00, time zone Asia/Kolkata
   (a few minutes before 9 is fine and avoids the busy top of the hour).
3. Prompt (copy exactly):

   > Follow the instructions in content/routines/morning-posts.md on the main branch of
   > ai-for-decision/NPS-Tracker, section "Instructions for Claude". Never post to any social network, never push
   > to main or the data branch, one GitHub issue per new session.

4. The environment must allow GitHub (clone, push a branch, create issues), `raw.githubusercontent.com`
   (the shared database) and Python packages (PyPI). Save, then use **Run now** once to test it.
