# A question shows a banner, and its answer box watches the question

- Status: accepted
- Date: 2026-12-22
- Follows: [rules-revision-4](rules-revision-4.md), [explicit-answers-v4](explicit-answers-v4.md), [relays-keep-their-release](relays-keep-their-release.md)
- Applies to: `payload/agents/lib/wb_relay/banner_helper.py`, `payload/agents/lib/wb_relay/runtime/banner.py`, `runtime/status.py`, `runtime/strip.py`, `pickers.py`, `payload/workspace/menu.py`, `payload/workspace/listbox.py`
- Enforced by: `tests/relay/runtime/test_banner_helper.py`, `tests/relay/runtime/test_banner.py`, `tests/workspace/test_menu.py`, `tests/workspace/test_listbox.py`, review

## Decision

A question for the person shows up by itself and goes away when it no longer waits. No answer window opens until the person clicks.

- **One banner per relay,** for its most pressing open question: a blocking one first, else the oldest. A blocking question takes the banner from an ordinary one, which is offered again later. A question the person has clicked or dismissed is not offered again by the same relay process; after a reopen a still-open one may show once more.
- **It names who and which, never what was asked:** the role, the relay's number, the question's number and how many others wait. It has an **Answer** button, and a click on it does the same.
- **It stays.** It is sent with critical urgency, because on GNOME a normal banner leaves after seconds whatever time it asks for. It is withdrawn when the question is answered, settled or timed out, while the relay is paused (a blocking question's stays), and when the relay stops, before the farewell and any shutdown warning.
- **A helper of the relay's own sends it** and keeps one connection to the notification service, because only the sender may close a banner and only it hears the click. The end of the helper's input withdraws its banners, so a relay that dies leaves none. It never starts a notification service. Where it cannot send (no session bus, no service, or one without buttons) the strip says so once and nothing else changes; there is then no notice for a question.
- **A click is bound to its relay and question.** The relay, the question, who asked and when go with the click, and the box compares them with what it finds before opening, under the lock and before sending. A click that no longer matches opens nothing and leaves a line in the relay's log.
- **One answer box per question,** by a lock that the menu and `agent-pair action` both take.
- **The box says "submitted",** never "delivered": the relay applies the answer at its next step, and a relay that stops first never takes it.
- **The box watches its question** (the Workspace's own dialog only). While it cannot be sure the question is open, Send is off. Once the question has gone, an untouched box closes; one with words in it, or with a word being composed, stays and offers Copy and Close. Nothing is sent or copied by itself, and the question is read once more before an answer is queued.
- **A capability in the status decides,** not the rules number: relays started from this release publish their id and `watched-questions`. An older relay keeps the ten-second notice and an unwatched box.

## Rejected

- **The answer box opening by itself:** on this desktop a new window can take the keyboard while the person types or dictates.
- **A waiting `notify-send` for the banner:** it closes its banner on an interrupt only once it is waiting, so a short-lived question or a dying relay can leave a critical banner behind.
- **One banner per question:** the desktop shows one at a time, so a blocking question could wait behind an ordinary one.
- **The question's words on the banner:** it stays on screen, also over a full-screen window.

## Waiting

A receipt that the relay took an answer; one answer box, and one queue of banners, across relays; remembering a dismissal across a reopen; the relay of four on version 3 rules.

## Not seen live

What the desktop does with the banner is taken from the notification specification and GNOME Shell's source, and the tests play it with a stand-in on a private bus. No real banner has been looked at: whether it stays, whether the pointer over it moves the keyboard, whether the box comes to the front after a click, and whether copied words survive the box closing are not shown.

## To turn it

`CRITICAL` in `banner_helper.py` is the urgency. `AGENT_PAIR_BANNER=none` in the relay's environment gives the ten-second notice again.
