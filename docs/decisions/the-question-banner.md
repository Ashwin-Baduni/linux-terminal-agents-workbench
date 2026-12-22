# A question shows a banner, and its answer box watches the question

- Status: accepted; since v4.2.7 the answer box opens by itself and the banner is a choice (see the update)
- Date: 2026-12-22
- Follows: [rules-revision-4](rules-revision-4.md), [explicit-answers-v4](explicit-answers-v4.md), [relays-keep-their-release](relays-keep-their-release.md)
- Applies to: `payload/agents/lib/wb_relay/banner_helper.py`, `payload/agents/lib/wb_relay/runtime/banner.py`, `runtime/box.py`, `runtime/status.py`, `runtime/strip.py`, `pickers.py`, `payload/workspace/menu.py`, `payload/workspace/listbox.py`
- Enforced by: `tests/relay/runtime/test_banner_helper.py`, `tests/relay/runtime/test_banner.py`, `tests/relay/runtime/test_box.py`, `tests/workspace/test_menu.py`, `tests/workspace/test_listbox.py`, review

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

## Update 2026-12-22 (v4.2.7): the answer box opens by itself

The person chose this after seeing a real banner: he wants the answer box itself to come up, because desktop notifications are often off on his desktop and then never show. It overturns the first rejection above, for relays started from v4.2.7.

- **Three ways a question reaches him,** read once when the relay's process starts: **box** (the default), **banner** (v4.2.6's, above) and **none** (the ten-second notice). `AGENT_PAIR_QUESTION` names one; unset, `AGENT_PAIR_BANNER=none` means none, which the tests and the trials set.
- **The relay opens it,** through the start a click on a banner takes, once per question for the life of the relay's process; after a reopen a still-open one may open once more. Which question, and what a pause holds back, are as for the banner.
- **At a pause in his input:** after 2 seconds without keyboard or pointer input, after 60 seconds at the latest, and after 5 seconds where the desktop gives no reading (GNOME's idle monitor is asked, by the bus address, without waiting).
- **One self-opened box per desktop.** Every answer box holds one shared lock; a self-opened one holds a second, alone, and starts only if no box holds the first. A box he opens is never held back.
- **A stray key does nothing:** no default button and no button takes the keyboard; Send is a click or Ctrl+Enter, which does nothing while Send is off or a word is being composed; Escape closes only an untouched box. In v4.2.7 a line under the field said that the box had opened by itself; from v4.2.8 there is no such line, the behaviour being the same (Ctrl+Enter is in `docs/workspace.md`).
- **Nothing else is opened.** Without a screen the environment names, or without the Workspace's own dialog, the relay starts nothing further, says so once on the strip and gives the ten-second notice. It never opens zenity on its own.
- **The box's layout,** his change after seeing a sample of it: the heading is the asked time, the asker and what they did; under it the relay and its workspace, then its folder with the home as `~`, to tell boxes apart; then the question and the answer field, four lines tall. No label over the field, which keeps its name for screen readers, and no sentence about what Send does (that is in `docs/workspace.md`, and the box still says it when a send could not be confirmed). The dialog is as tall as the question needs up to three quarters of the screen, sized before it is shown, so it is placed by the size it keeps. Where the question scrolls, its scroll bar is drawn all the time (v4.2.8), and from v4.2.9 as a thin track in the edge grey with its slider in the side grey, the slider never shorter than 48 pixels: a slider alone read as a blob that did not say it moves. The overlay bars that come and go, as in the answer field and the lists, are left as they were.
- **No Copy button,** in any answer box: when the question has gone, the words stay in the field, to be selected and no longer edited.
- **The relay's log keeps the banner sender's error output.**

**Accepted costs of the choice.** A new window may take the keyboard when it appears; the program cannot refuse that, so the pause and the rules above make a lost keystroke unlikely and a wrong Send very unlikely, not impossible. The box shows the question's words, also on a shared screen or over a full-screen window, which the banner did not. The idle reading counts keys and pointer only, so speaking without touching anything reads as a pause.

**Seen live once, before the release:** an answer box opened from a background process, with no activation token, came up where he could see and use it. **Not seen live:** a relay opening one, what happens to keys typed as it appears, and the reading of the real idle monitor by a relay.

**To turn it:** `AGENT_PAIR_QUESTION=banner` or `none` in the relay's environment.

## Update 2026-12-23: the weak spots of the box

The rules above stand. What changes is what may count as shown, gone or free.

- **Shown means shown.** A question counts as shown only when its box was on the screen and the relay still wrote its status: the box leaves a mark, and a held lock alone is no proof. A pause, a display that fails or a passing lock keeps the question open for a later box; a box the person closed is not opened again. While another box holds the desktop, the strip says that this question waits for it.
- **The box's relay is checked, not assumed.** The status carries the identity of the relay's process (boot, process id and start time). A box closes, or keeps its words with **Send** off, only when the status is old **and** that process is confirmed dead. Anything that cannot be read is unknown, and unknown changes nothing. A revived relay writes its own identity and the box goes on watching.
- **A lock error is not a free lock.** Only real contention means busy. A lock that cannot be used makes a self-opened box unavailable, and the notice comes; a person's click never passes a box known to be open.
- **A self-opened box that cannot reach its display** says that it cannot show, never that the person cancelled.
- **Pause, identity and the question are read again under the lock** before the box is shown.
- **The idle reading is fresh:** one older than a second is thrown away and taken again, without waiting on it.
- **The relay's log says what was seen:** that a box opened by itself and how it ended (closed, submitted, gone), with the question's number and never the answer. Submitted is not accepted.
- **The banner,** where chosen, follows the count of others that wait, and one question keeps one banner when it is withdrawn and offered again at once.

**Limits.** One box per desktop holds while the Workspace process that opened it lives. A display that failed is not tried again by that relay process. None of this update has been seen on the real desktop.
