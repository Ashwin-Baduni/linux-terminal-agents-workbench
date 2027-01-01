# A usage limit with a known end is waited out, or pauses the relay

- Status: accepted
- Date: 2027-01-02
- Applies to: `payload/agents/lib/wb_relay/protocol/outage.py`, `shared/limit_time.py`, `runtime/inbox.py`, `shared/runtime.py` (`countdown_while_paused`), the pair, the three and the four, relays started from v4.5.0 (rules revision 12)
- Enforced by: `tests/relay/protocol/test_outage.py`, `tests/relay/runtime/test_outage.py`

## Decision

Where the vendor's words name the time a usage limit ends, type nothing to that member before it. Wait out a limit that ends within five and a half hours. For a later one, let the others finish, then pause the relay with all work open; that pause does not keep the PC on. Where the words name no time, retry as before.

## Why

A usage limit was retried after 5, 15, 30 and then every 60 minutes, for as long as it lasted. That suits a limit of an hour or two. A weekly limit lasts days: the relay kept trying, stayed "running" and held the PC on all night, although nobody could move the work, and the person was not told when it would end. Both vendors already say the time in the error the relay receives.

The line is five and a half hours because a Claude session limit runs on a five-hour window. It must be waited out, as it always was, so that a relay left overnight carries on by itself; only a longer limit, such as a weekly one, may pause it and let the PC go off.

## Options considered

- **Chosen:** read the time, wait when it is near, pause when it is far and nothing else can move. The others' work is finished first, nothing is lost, and Resume is all that is needed.
- **Rejected:** a line of three hours. A session limit three to five hours away would pause the relay and, with the shutdown chosen, switch the PC off on work that would have carried on.
- **Rejected:** stop the relay as stuck. A stop ends it; the open work would have to be set up again days later.
- **Rejected:** pause at once. Other members can still finish what they hold.
- **Rejected:** read the limit from session files or an account page. The error words are already in hand and need no new access.

## Consequences

- A member that is out is listed in the saved state; the quiet ladder leaves its work alone and does not climb to it.
- A turn of it that ends, **Try again** and **Resume** take it back at once, since usage may have been bought.
- The countdown beside a paused relay gives way to any click or hook event, which the relay then applies.
- A date is read only with its month named. Anything else stays unknown and is retried as before.

## How to check

The two test files, for every shape.
