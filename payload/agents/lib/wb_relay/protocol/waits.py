"""Reading PAIR-WAIT since revision 10 (decision: rules-revision-10).

Only a time in the time position is special. A colon starts free text. An unreadable time is a fault at binding
rather than at header recognition, so a private turn's ignored wait cannot invalidate a note beside it.
The runtime supplies the local clock as a function of an instant. No timezone or clock lookup here.
"""
import re

from .types import Fault, MINUTE

CLOCK = re.compile(r'(?:(?:until|at|till|by)\s+)?(\[?)(\d{1,2}):(\d\d)(\]?)(?=$|[\s:.,;–—-])', re.I)
SHORT = re.compile(r'(\d{1,3})h(\d{2})m?\b', re.I)
UNCLEAR = re.compile(r'(?:(?:until|at|till|by)\s+)?\[?\d+:|[~≈]?\d+(?:\.\d+)?(?:\s*$|[-–—]\d|[hms]\d)', re.I)
PREFIX = re.compile(r'^(?:[-–—]|about|for|in|around)\s+', re.I)
TIGHT = re.compile(r'[-–—]\d')  # a negative length at the start, a range immediately after a time
INVALID = '?'


def utc(seconds):
    """The protocol's default (synthetic clocks start at midnight)."""
    minute = int(seconds // MINUTE)
    return f'{minute // 60 % 24:02d}:{minute % 60:02d}'


def parse(part, rest, span):
    """Fill a wait's clock or length and return the rest of its line, the reason."""
    found = CLOCK.match(rest)
    if found:
        left, hour, minute, right = found.groups()
        tail = rest[found.end():]
        if (bool(left) != bool(right) or int(hour) > 23 or int(minute) > 59
                or TIGHT.match(tail) or re.match(r'(?::\d|[ap]\.?m\b)', tail.strip(), re.I)):
            part.clock = INVALID
        else:
            part.clock = f'{int(hour):02d}:{minute}'
        return tail.strip()

    # Only consume the introductory word or dash when a length actually follows it.
    length = PREFIX.sub('', rest).lstrip('~≈').lstrip()
    compact = SHORT.match(length)
    found = span.match(length)
    if compact:
        hours, minutes = compact.groups()
        if int(minutes) >= 60:
            part.clock = INVALID
        part.span = f'{hours}h {minutes}m'
        tail = length[compact.end():]
    elif found:
        part.span = found[1].strip()
        # SPAN consumes trailing spaces. Keep them until we have ruled out a tight range.
        tail = length[len(part.span):]
    else:
        if UNCLEAR.match(length) or TIGHT.match(length):
            part.clock = INVALID
        return rest
    if TIGHT.match(tail):
        part.clock = INVALID
    return tail.strip()


def delay(now, clock, label, shortest, longest):
    """Seconds to the next real occurrence in range. A repeated hour can have two of them and a skipped hour none.
    Walk real minute boundaries (at most four hours ahead and ten minutes back), including across local midnight.
    A wait for a minute just missed gets the minimum delay. A future occurrence takes precedence in a repeated hour.
    """
    if label == INVALID:
        return None
    minute = now - now % MINUTE
    for offset in range(1, int(longest // MINUTE) + 1):
        instant = minute + offset * MINUTE
        if clock(instant) == label:
            return max(shortest, instant - now)
    for offset in range(11):
        instant = minute - offset * MINUTE
        if now - instant <= 10 * MINUTE and clock(instant) == label:
            return shortest
    return None


def fault(part, number):
    """Name the actual item or keep the example unnumbered for the member's own job."""
    item = f' #{number}' if number else ''
    return Fault('wait-time', part.line, f'line {part.line}: unclear or out-of-range wait time (for 20 minutes, '
                 f'use PAIR-WAIT{item} 20m)')
