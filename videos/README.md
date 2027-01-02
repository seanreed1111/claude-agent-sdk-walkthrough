# Explainer videos for the lessons

Short, silent videos with captions that show what a lesson is about before you start it. Everything a video says is also text in its lesson.

| Video | Lesson | Drawn by |
|---|---|---|
| [Long runs that forget their rules](lesson-08-long-runs-that-forget.mp4), 58 seconds, claude-agent-sdk 0.2.205 | [Lesson 8](../posts/08-long-runs/docs/lesson-long-runs-that-forget.md) | [`lesson_08_long_runs.py`](lesson_08_long_runs.py) |
| [Skills that really load](lesson-09-skills-that-really-load.mp4), 58 seconds, claude-agent-sdk 0.2.205 | [Lesson 9](../posts/09-skills-that-load/docs/lesson-skills-that-really-load.md) | [`lesson_09_skills_that_load.py`](lesson_09_skills_that_load.py) |
| [Tools the model uses well](lesson-10-tools-the-model-uses-well.mp4), 58 seconds, claude-agent-sdk 0.2.205 | [Lesson 10](../posts/10-tools-that-work/docs/lesson-tools-the-model-uses-well.md) | [`lesson_10_tools_that_work.py`](lesson_10_tools_that_work.py) |
| [Approvals that can take days](lesson-11-approvals-that-can-take-days.mp4), 58 seconds, claude-agent-sdk 0.2.205 | [Lesson 11](../posts/11-approvals-that-can-wait/docs/lesson-approvals-that-can-take-days.md) | [`lesson_11_approvals_that_wait.py`](lesson_11_approvals_that_wait.py) |

GitHub doesn't play a video file that is part of a repository (tried on January 2, 2027): it removes `<video>` from Markdown, and a file's page only offers the download. So a lesson shows the first picture as a link. Attached to a page in GitHub's own editor, or on a website, the same file plays in place.

The videos are drawn in Python and encoded by ffmpeg, so a changed lesson only needs a changed line and a new run. [`explainer.py`](explainer.py) has the drawing tools. The captions end at three quarters of the height, because on a phone the player's buttons cover what is below. For a new video, copy a storyboard and change its scenes.

On Ubuntu in WSL, you need ffmpeg and the two fonts. uv gets Pillow for the one run:

```bash
sudo apt-get install -y ffmpeg fonts-inter fonts-dejavu-mono
uv run --no-project --with pillow==13.0.0 videos/lesson_09_skills_that_load.py --stills /tmp/stills   # pictures, to check the layout
uv run --no-project --with pillow==13.0.0 videos/lesson_09_skills_that_load.py                        # the video and its first picture
```
