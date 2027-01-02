"""When a usage limit ends, read from the vendor's own words (decision: a-limit-with-a-known-end).

Codex: "try again at Jan 8th, 2027 6:55 AM" (the time alone on the same day), older "try again in 2 days 3 hours".
Claude Code: "resets 10:50am (Europe/London)", "resets Jan 8 at 6am". A month is read only by its whole name or a usual
short form, and a time zone written beside the time must be one this system knows. Anything else stays unknown: the
relay then waits as it did before."""
from datetime import datetime, timedelta
import re
import time
from zoneinfo import ZoneInfo

FARTHEST = 35 * 86400   # no usage window is longer than a month
PASSED = 15 * 60        # a bare time this little in the past has just passed; further back it means tomorrow
NAMES = ('january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november',
         'december')
MONTHS = {**{name: number for number, name in enumerate(NAMES, 1)},
          **{name[:3]: number for number, name in enumerate(NAMES, 1)}, 'sept': 9}
AT = re.compile(r'(?:try again at|\bresets(?: at)?) +'
                r'(?:(?P<month>' + '|'.join(MONTHS) + r')\b\.? (?P<day>\d{1,2})(?:st|nd|rd|th)?,?(?: (?P<year>\d{4}),?)?'
                r'(?: at)? +)?(?P<hour>\d{1,2})(?::(?P<minute>\d\d))? ?(?P<half>[ap])\.?m\b\.?'
                r'(?: *\((?P<zone>[^()]*)\))?', re.I)
ZONE_AFTER = re.compile(r'[ \t]*(?:\(|(?:UTC|GMT)\b|[+-]\d|[A-Z]{2,5}\b)')   # a zone written some other way
IN = re.compile(r'try again in ((?:\d+ (?:day|hour|minute)s?[ ,]*(?:and )?)+)', re.I)
SECONDS = {'d': 86400, 'h': 3600, 'm': 60}


def ends(words, now):
    """The time the limit ends, as seconds since the epoch, or None when the words do not say."""
    found = IN.search(words)
    if found:
        parts = re.findall(r'(\d+) (day|hour|minute)', found[1], re.I)
        return _ahead(now + sum(int(count) * SECONDS[unit[0].lower()] for count, unit in parts), now)
    found = AT.search(words)
    if not found or not 1 <= int(found['hour']) <= 12 or ZONE_AFTER.match(words, found.end()):
        return None
    try:
        here = datetime.fromtimestamp(now, None if found['zone'] is None else ZoneInfo(found['zone']))
        when = here.replace(hour=int(found['hour']) % 12 + (12 if found['half'].lower() == 'p' else 0),
                            minute=int(found['minute'] or 0), second=0, microsecond=0)
        if found['month']:
            when = when.replace(year=int(found['year'] or here.year), day=1,
                                month=MONTHS[found['month'].lower()]).replace(day=int(found['day']))
            if not found['year'] and when.timestamp() < now - PASSED:
                when = when.replace(year=when.year + 1)
        elif when.timestamp() < now - PASSED:
            when += timedelta(days=1)
        return _ahead(when.timestamp(), now)
    except (ValueError, KeyError, OverflowError, OSError):   # a date that is none, or a time zone this system has not
        return None


def when(until, now):
    """'06:55' today, else 'Fri 8 Jan 06:55'."""
    at = time.localtime(until)
    clock = time.strftime('%H:%M', at)
    return clock if at[:3] == time.localtime(now)[:3] else f'{time.strftime("%a", at)} {at.tm_mday} ' \
        f'{time.strftime("%b", at)} {clock}'


def _ahead(until, now):
    return until if now < until <= now + FARTHEST else None
