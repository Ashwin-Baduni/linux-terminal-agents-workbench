---
name: times-from-the-clock
description: Run date before writing any time into a log, plan, record or report; show clock times on the 24-hour clock (17:35, 17:35:08) and lengths in plain units
metadata:
  type: feedback
---

Before you write a time into a log, a plan, a pre-registration, a record or a report, run `date` and copy what it shows. Never estimate the time from how long the work felt. Show every clock time on the 24-hour clock: `17:35` or `17:35:08`.

**Why:** estimated times are often wrong by many minutes, and in a record the order of times is evidence: a guessed time can make an honest prediction look as if it was written after the result. One clock format everywhere means a time is never misread.

**How to apply:**
- Run `date` in the same step as the entry you write, every time: it is cheap.
- For a moment that has already passed, write "about" and the source of the time, for example "about 14:10 (the file's modification time)".
- Clock times always on the 24-hour clock, never a 12-hour form. Lengths in words or plain units ("65 minutes", "1.5 hours", "40m"), never hours and minutes run together into one token.
- Dates as `2026-01-31`.
