#!/usr/bin/env python3
"""The views deck in real browsers: every click and key path of docs/views/index.html, driven in headless Firefox (the
browser the deck is read in) and Chromium with Playwright. Not a suite of tests/run.py, which installs no browser;
run it by hand after a build, with no screen:

  env -u DISPLAY -u TMUX -u TMUX_PANE WAYLAND_DISPLAY=no-screen \\
      uvx --with playwright==1.63.0 python tests/views/browser_check.py [--browser firefox] [--browser chromium]

It checks Back, Next, the arrow keys and the slide number in the address; the menu explorer's places, rows, keys,
Back and path; both pairing walks; each live dialog of chapter 4 (a button rose under the pointer, a row grey under it,
a click and Up and Down moving the rose row, the chosen fill under the pointer and after a key, Enter and Choose
opening the explorer, the Live / Photo switch, a drop-down); each live menu (a row rose under the pointer or the keys, a click opening the explorer or saying what it
runs); the relay's tab strip (a click, Left and Right); Space on a button; Read closer on a terminal picture at 390, 759
and 761 pixels; Read messages in each animation, with motion and reduced; a swipe, and a touch inside a picture, with a
second finger or after a cancel that does not turn the slide; the layout at 1440x900 and 390x844 (nothing wider than
the screen) and print. The four-agent walk is checked step by step against its own photographs and team, inside each
guided step's hold (the guided dialog row is the chosen one, named in the note, with no line around it), and a detour
by hand to three agents shows none of them. Colours are the ones views.json recorded from the menu and dialog styles, and rose is
palette.py's. Prints one line per check, PASS, FAIL or SKIP (with why), and exits 1 on any FAIL."""
import argparse
import json
from pathlib import Path
import re
import sys

REPO = Path(__file__).resolve().parents[2]
PAGE = REPO / 'docs/views/index.html'
sys.path.insert(0, str(REPO / 'payload/workspace'))
import palette  # noqa: E402  the one palette: rose is ROLES['you']

LOOK = json.loads((REPO / 'docs/views/views.json').read_text())['facts']['explorer']['look']
CHAPTER_FOUR = ('buttons', 'hover', 'select', 'workspaces', 'needs-you', 'new-pair')
LIVE_MENUS = ('plain-terminal', 'right-click', 'right-click-elsewhere')
ANIMATED = ('pair-animated', 'four-animated', 'v4-pair-animated', 'v4-four-animated', 'v4-three-animated')
CHANGED = CHAPTER_FOUR + LIVE_MENUS + ('relay-tabs', 'explorer', 'pair-path', 'four-path') + ANIMATED


def rgba(value):
    """A CSS colour (#rrggbb, rgb(), rgba()) as (r, g, b, alpha)."""
    value = value.strip()
    if value.startswith('#'):
        return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5)) + (1.0,)
    numbers = [float(n) for n in re.findall(r'[\d.]+', value)]
    return tuple(int(n) for n in numbers[:3]) + (numbers[3] if len(numbers) > 3 else 1.0,)


def same(a, b):
    a, b = rgba(a), rgba(b)
    return a[:3] == b[:3] and abs(a[3] - b[3]) < 0.02


class Run:
    def __init__(self, name):
        self.name, self.failed, self.lines = name, 0, []

    def check(self, what, ok, detail=''):
        word = 'PASS' if ok else 'FAIL'
        self.failed += 0 if ok else 1
        print(f'{self.name:8} {word} {what}' + (f': {detail}' if detail and not ok else ''), flush=True)

    def skip(self, what, why):
        print(f'{self.name:8} SKIP {what}: {why}', flush=True)


def style(locator, name):
    return locator.evaluate(f'e => getComputedStyle(e)[{name!r}]')


def slide_number(page):
    return page.inner_text('#count').split('/')[0].strip()


def go(page, url, sid):
    """Open the slide whose section has id sid (by its number in the address), and return the number."""
    number = page.evaluate(f"() => [].indexOf.call(document.querySelectorAll('.slide'), document.getElementById({sid!r})) + 1")
    page.goto(f'{url}#{number}')
    page.wait_for_timeout(250)
    return number


def fresh(page, url, sid):
    """The slide sid in a page loaded anew: nothing clicked before carries over."""
    page.goto('about:blank')
    page.goto(url)
    return go(page, url, sid)


def deck_navigation(page, url, run):
    page.goto(url + '#1')
    page.wait_for_timeout(250)
    total = page.evaluate("() => document.querySelectorAll('.slide').length")
    run.check('the page opens on slide 1', slide_number(page) == '1')
    page.click('#next')
    run.check('Next moves to slide 2 and the address says #2', slide_number(page) == '2' and page.url.endswith('#2'))
    page.keyboard.press('ArrowRight')
    run.check('ArrowRight moves to slide 3', slide_number(page) == '3')
    page.keyboard.press('ArrowLeft')
    run.check('ArrowLeft moves back to slide 2', slide_number(page) == '2')
    page.click('#prev')
    run.check('Back moves to slide 1, and Back is then off', slide_number(page) == '1' and page.is_disabled('#prev'))
    page.keyboard.press('End')
    run.check('End shows the last slide', slide_number(page) == str(total))
    page.keyboard.press('Home')
    run.check('Home shows the first slide', slide_number(page) == '1')
    page.goto(url + '#9')
    page.wait_for_timeout(250)
    run.check('#9 in the address opens slide 9', slide_number(page) == '9'
              and page.locator('.slide.on').get_attribute('id') == 'explorer')


def explorer(page, url, run):
    number = go(page, url, 'explorer')
    xp = page.locator('#explorer .xp')
    crumbs = xp.locator('.xcrumbs')
    xp.locator('.xtabs button', has_text='The Directory').click()
    run.check('the explorer: a place shows its first list', 'The Directory' in crumbs.inner_text()
              and xp.locator('.xstage .xm .row').count() > 5)
    row = xp.locator('.xstage .xm .row', has_text='Pairing agents')
    row.hover()
    run.check('the explorer: a first-list row is rose under the pointer', same(style(row, 'color'), LOOK['menu']['sel_fg'])
              and same(style(row, 'backgroundColor'), LOOK['menu']['sel_bg']))
    row.click()
    run.check('the explorer: a click opens the next step', crumbs.inner_text().endswith('Pairing agents')
              and xp.locator('.xstage .xd .xl .row').count() >= 3)
    xp.locator('.xstage').focus()
    page.keyboard.press('ArrowDown')
    run.check('the explorer: Down moves the rose row and not the slide',
              xp.locator('.xstage .xl .row.sel').inner_text() == 'Pair three agents' and slide_number(page) == str(number))
    page.keyboard.press('ArrowUp')
    run.check('the explorer: Up moves it back', xp.locator('.xstage .xl .row.sel').inner_text() == 'Pair two agents')
    page.keyboard.press('ArrowDown')
    page.keyboard.press('Enter')
    run.check('the explorer: Enter opens the rose row', 'Three agents' in crumbs.inner_text())
    xp.locator('.xstage .xb button', has_text='Back').click()
    run.check('the explorer: Back goes one step back', crumbs.inner_text().endswith('Pairing agents'))
    xp.locator('.xstage').focus()
    page.keyboard.press('ArrowDown')
    page.keyboard.press('ArrowDown')
    run.check('the explorer: two Downs reach Pair four agents',
              xp.locator('.xstage .xl .row.sel').inner_text() == 'Pair four agents')
    page.keyboard.press('Enter')
    run.check('the explorer: Enter opens four agents', 'Four agents' in crumbs.inner_text())
    xp.locator('.xstage .xb button', has_text='Back').click()
    button = xp.locator('.xstage .xb button', has_text='Choose')
    button.hover()
    run.check('the explorer: a button is rose under the pointer', same(style(button, 'color'), palette.ROLES['you']))
    xp.locator('.xcrumbs a', has_text='Right-click').click()
    run.check('the explorer: the path\'s first link goes back to the first list', xp.locator('.xstage .xm').count() == 1)
    xp.locator('.xstage .xm .row', has_text='Copy everything').click()
    run.check('the explorer: a row that acts shows what it does', xp.locator('.xstage .xt .xwhat').count() == 1)


def side_photo(page, xp):
    """Which walk photograph the explorer shows beside its step (walk-four-N), or what else it shows."""
    img = xp.locator('.xside img')
    if not img.count():
        return 'none'
    src = img.first.get_attribute('src')
    for n in range(1, 6):
        if page.locator(f'#img-walk-four-{n}').get_attribute('src') == src:
            return f'walk-four-{n}'
    return 'another photograph'


# The four-agent walk: the step each Next reaches and the photograph beside it (decision: plain-and-true-views).
FOUR_WALK = [('Pairing agents', 'walk-four-1'), ('Four agents · Orchestrator', 'walk-four-2'),
             ('Four agents · Researcher', 'walk-four-3'), ('Four agents · Auditor', 'walk-four-4')]
FOUR_TEAM = ('Orchestrator: Agent 1 · Claude', 'Researcher: Agent 2 · Codex', 'Auditor: Agent 3 · Claude',
             'Coder: Agent 4 · Codex')


def hold(page, xp, n, run):
    """Inside a guided step's 650 ms hold (decision: chosen-row-fill). The first list, a tmux menu, lights its row; in
    a dialog the guided row is the chosen one, drawn with the stylesheet's fill and no line around it, and the note
    names it in words. The four walk picks the second row once and then rows already chosen; Next keeps the focus."""
    on_next = xp.locator('.xnext').evaluate('e => document.activeElement === e')
    if xp.locator('.xstage .xm').count():
        run.check(f'the four walk, Next {n + 1}: inside the hold the first list lights the guided row',
                  xp.locator('.xstage .xm .row.pulse').count() == 1 and on_next)
        return
    chosen = xp.locator('.xstage .xl .row.sel')
    words = chosen.inner_text() if chosen.count() == 1 else ''
    note = xp.locator('.xnote').inner_text()
    plain = chosen.count() == 1 and same(style(chosen, 'backgroundColor'), LOOK['dialog']['row_sel_bg']) and \
        style(chosen, 'outlineStyle') == 'none' and style(chosen, 'boxShadow') == 'none'
    run.check(f'the four walk, Next {n + 1}: inside the hold the guided row is the chosen one, said in the note, '
              'with no line around it', plain and note == f'Choosing {words}' and on_next
              and xp.locator('.xstage .xl .row.pulse').count() == 0, f'{note!r} / {words!r}')


def walks(page, url, run):
    for sid, picks in (('pair-path', 4), ('four-path', 5)):
        go(page, url, sid)
        xp = page.locator(f'#{sid} .xp')
        for n in range(picks):
            xp.locator('.xnext').click()
            page.wait_for_timeout(200)
            if sid == 'four-path':
                hold(page, xp, n, run)
            page.wait_for_timeout(600)
            if sid == 'four-path' and n < len(FOUR_WALK):
                title, photo = FOUR_WALK[n]
                run.check(f'the four walk, Next {n + 1}: {title} beside its own photograph',
                          xp.locator('.xcrumbs').inner_text().endswith(title) and side_photo(page, xp) == photo,
                          f'{xp.locator(".xcrumbs").inner_text()} / {side_photo(page, xp)}')
        run.check(f'the {sid} walk reaches its last step by Next', xp.locator('.xstage .xt').count() == 1,
                  xp.locator('.xcrumbs').inner_text())
        task = xp.locator('.xstage .xt').inner_text()
        if sid == 'four-path':
            run.check('the four walk: the task names the team it chose, beside the task photograph',
                      all(line in task for line in FOUR_TEAM) and side_photo(page, xp) == 'walk-four-5',
                      f'{task[:200]!r} / {side_photo(page, xp)}')
        else:
            run.check('the pair walk: the task names its team and shows no four-agent photograph',
                      'Orchestrator: Agent 1 · Claude' in task and 'Coder: Agent 2 · Codex' in task
                      and not side_photo(page, xp).startswith('walk-four'), f'{task[:200]!r} / {side_photo(page, xp)}')
        xp.locator('.xnext').click()
        page.wait_for_timeout(300)
        run.check(f'the {sid} walk ends on the running relay', xp.locator('.xstage figure.screen').count() == 1)
    # A detour by hand in the four's walk: Pair three agents shows none of the four-agent photographs.
    xp.locator('.xagain').click()
    xp.locator('.xstage .xm .row', has_text='Pairing agents').click()
    xp.locator('.xstage .xl .row', has_text='Pair three agents').click()
    page.wait_for_timeout(300)
    run.check('a detour to three agents shows no photograph of the four-agent walk',
              'Three agents' in xp.locator('.xcrumbs').inner_text() and not side_photo(page, xp).startswith('walk-four'),
              f'{xp.locator(".xcrumbs").inner_text()} / {side_photo(page, xp)}')
    number = slide_number(page)
    xp.locator('.xagain').click()
    xp.locator('.xnext').focus()
    before = xp.locator('.xcrumbs').inner_text()
    page.keyboard.press(' ')
    page.wait_for_timeout(800)
    run.check('Space on a focused button presses it and does not move the slide',
              slide_number(page) == number and xp.locator('.xcrumbs').inner_text() != before)


def live_dialogs(page, url, run):
    rose, grey = palette.ROLES['you'], LOOK['dialog']['row_hover']
    for sid in CHAPTER_FOUR:
        number = go(page, url, sid)
        figures = page.locator(f'#{sid} figure.dlg.live')
        count = figures.count()
        run.check(f'{sid}: every dialog is drawn live', count >= 2 and count == page.locator(f'#{sid} figure.dlg').count())
        for n in range(count):
            fig = figures.nth(n)
            name = f'{sid} #{n + 1}'
            box = fig.locator('.lv')
            img = fig.locator('img')
            run.check(f'{name}: the live dialog shows and its photograph waits behind the switch',
                      box.locator('.xd').count() == 1 and box.is_visible() and not img.is_visible())
            button = box.locator('.xb button').last
            button.hover()
            run.check(f'{name}: a button is rose under the pointer', same(style(button, 'color'), rose)
                      and same(style(button, 'borderTopColor'), rose))
            page.mouse.move(0, 0)
            run.check(f'{name}: no button is rose at rest',
                      not any(same(style(box.locator('.xb button').nth(k), 'color'), rose)
                              for k in range(box.locator('.xb button').count())))
            rows = box.locator('.xl .row')
            if rows.count() >= 2:
                other = rows.nth(1) if 'sel' not in (rows.nth(1).get_attribute('class') or '') else rows.nth(0)
                other.hover()
                run.check(f'{name}: a row under the pointer only greys', same(style(other, 'backgroundColor'), grey)
                          and not same(style(other, 'color'), rose))
                other.click()
                run.check(f'{name}: a click makes that row the rose one', 'sel' in other.get_attribute('class')
                          and same(style(other, 'color'), rose) and box.locator('.xl .row.sel').count() == 1)
                run.check(f'{name}: the clicked row keeps the chosen fill while the pointer rests on it',
                          same(style(other, 'backgroundColor'), LOOK['dialog']['row_sel_bg']))
                box.focus()
                first = box.locator('.xl .row.sel').inner_text()
                page.keyboard.press('ArrowDown')
                moved = box.locator('.xl .row.sel').inner_text()
                if moved != first:
                    run.check(f'{name}: after a key moves it, the chosen row has the fill and the row under the '
                              'pointer greys', same(style(box.locator('.xl .row.sel'), 'backgroundColor'),
                                                    LOOK['dialog']['row_sel_bg'])
                              and same(style(other, 'backgroundColor'), grey))
                page.keyboard.press('ArrowUp')
                back = box.locator('.xl .row.sel').inner_text()
                run.check(f'{name}: Down and Up move the rose row and not the slide',
                          (moved != first or rows.count() == 1) and back == first and slide_number(page) == str(number),
                          f'{first!r} -> {moved!r} -> {back!r}')
            combo = box.locator('.xfv.combo')
            if combo.count():
                before = combo.first.inner_text()
                combo.first.click()
                run.check(f'{name}: a click on a drop-down shows its next value', combo.first.inner_text() != before)
            fig.locator('.lp button[data-v=photo]').click()
            run.check(f'{name}: Photo shows the photograph instead', img.is_visible() and not box.is_visible())
            fig.locator('.lp button[data-v=live]').click()
            run.check(f'{name}: Live shows the live dialog again', box.is_visible() and not img.is_visible())
    # Choose and Enter in a live step open the explorer at that step's rose row.
    fresh(page, url, 'select')
    box = page.locator('#select figure.dlg.live').first.locator('.lv')
    box.focus()
    page.keyboard.press('Enter')
    page.wait_for_timeout(200)
    crumbs = page.locator('#explorer .xcrumbs').inner_text()
    run.check('a live step: Enter opens the explorer at its rose row', page.locator('.slide.on').get_attribute('id')
              == 'explorer' and 'Pairing agents' in crumbs and 'Three agents' in crumbs, crumbs)   # Down: the second row
    fresh(page, url, 'buttons')
    page.locator('#buttons figure.dlg.live').first.locator('.xb button', has_text='Choose').click()
    page.wait_for_timeout(200)
    crumbs = page.locator('#explorer .xcrumbs').inner_text()
    run.check('a live step: Choose opens the explorer at its rose row', page.locator('.slide.on').get_attribute('id')
              == 'explorer' and 'New conversation' in crumbs, crumbs)
    # The live Workspaces list (decision: workspaces-kept-and-pinned): a star on the pinned row only, and the fourth
    # button reading Pin or Unpin by the chosen row, on the first display, after a click and after a key.
    fresh(page, url, 'workspaces')
    box = page.locator('#workspaces figure.dlg.live').first.locator('.lv')
    pin, starred = box.locator('.xb button').last, box.locator('.xl .row.p2')
    stars = page.evaluate('''() => [...document.querySelectorAll('#workspaces .lv .xl .row')].map(r =>
        getComputedStyle(r.querySelector('span'), '::before').backgroundImage.includes('svg'))''')
    labels = [pin.inner_text()]
    starred.first.click()
    labels.append(pin.inner_text())
    box.focus()
    page.keyboard.press('ArrowDown')
    labels.append(pin.inner_text())
    run.check('the live Workspaces list: one starred row, and its fourth button reads Pin, Unpin on the starred row '
              'after a click, Pin again after Down', starred.count() == 1 and stars.count(True) == 1
              and labels == ['Pin', 'Unpin', 'Pin'], f'{stars} {labels}')


def live_menus(page, url, run):
    for sid in LIVE_MENUS:
        go(page, url, sid)
        menus = page.locator(f'#{sid} pre.term.live')
        run.check(f'{sid}: its menus are live', menus.count() >= 1)
        for n in range(menus.count()):
            go(page, url, sid)
            pre = page.locator(f'#{sid} pre.term.live').nth(n)
            label = pre.get_attribute('aria-label')
            rows = pre.locator('.mr:not(.dim)')
            row = rows.nth(1)
            row.hover()
            run.check(f'{label}: a row is rose under the pointer', same(style(row, 'backgroundColor'), LOOK['menu']['sel_bg'])
                      and same(style(row, 'color'), LOOK['menu']['sel_fg']))
            pre.focus()
            page.keyboard.press('ArrowDown')
            page.keyboard.press('ArrowDown')
            on = pre.locator('.mr.on')
            run.check(f'{label}: Down moves the rose row and not the slide', on.count() == 1
                      and page.locator('.slide.on').get_attribute('id') == sid)
            words = on.inner_text().strip()
            page.keyboard.press('Enter')
            page.wait_for_timeout(200)
            now = page.locator('.slide.on').get_attribute('id')
            if now == 'explorer':
                crumbs = page.locator('#explorer .xcrumbs').inner_text()
                outcome = page.locator('#explorer .xstage .xt .xwhat').count()
                run.check(f'{label}: Enter opens the explorer at that row ({words})', words.split(' (')[0] in crumbs
                          or outcome == 1, crumbs)
                go(page, url, sid)
                pre = page.locator(f'#{sid} pre.term.live').nth(n)
                pre.locator('.mr:not(.dim)').first.click()
                page.wait_for_timeout(200)
                run.check(f'{label}: a click opens the explorer', page.locator('.slide.on').get_attribute('id') == 'explorer')
            else:
                note = page.locator(f'#{sid} .mnote').nth(n).inner_text()
                run.check(f'{label}: Enter says what the row runs ({words})', now == sid
                          and ('Runs' in note or 'Opens' in note or 'Closes' in note), note)
                rows.first.click()
                note = page.locator(f'#{sid} .mnote').nth(n).inner_text()
                run.check(f'{label}: a click says what the row runs', note.startswith(('Runs', 'Opens', 'Closes')), note)


def tabs(page, url, run):
    number = go(page, url, 'relay-tabs')
    strip = page.locator('#relay-tabs [role=tab]')
    count = strip.count()
    run.check('the relay tabs: four names on a strip', count == 4, str(count))
    for n in range(count):
        strip.nth(n).click()
        shown = [page.locator('#relay-tabs [role=tabpanel]').nth(k).is_visible() for k in range(count)]
        run.check(f'the relay tabs: a click on {strip.nth(n).inner_text()} shows its capture alone',
                  shown == [k == n for k in range(count)] and strip.nth(n).get_attribute('aria-selected') == 'true')
    strip.nth(0).click()
    strip.nth(0).focus()
    page.keyboard.press('ArrowRight')
    run.check('the relay tabs: Right moves to the next tab and not the slide',
              strip.nth(1).get_attribute('aria-selected') == 'true' and slide_number(page) == str(number)
              and page.evaluate("() => document.activeElement.id") == strip.nth(1).get_attribute('id'))
    page.keyboard.press('ArrowLeft')
    page.keyboard.press('ArrowLeft')
    run.check('the relay tabs: Left wraps round to the last tab', strip.nth(count - 1).get_attribute('aria-selected') == 'true')


def layout(page, url, run, width, height):
    page.set_viewport_size({'width': width, 'height': height})
    page.goto(url.split('#')[0] + '?check#1')
    page.wait_for_selector('#deck-check', state='attached')
    report = json.loads(page.inner_text('#deck-check'))
    ids = page.evaluate("() => [].map.call(document.querySelectorAll('.slide'), s => s.id)")
    wide = [(ids[r['slide'] - 1], r['overflowX']) for r in report if r['overflowX']]
    tall = [(ids[r['slide'] - 1], r['overflowY']) for r in report if r['overflowY'] and ids[r['slide'] - 1] in CHANGED]
    run.check(f'{width}x{height}: no slide wider than the screen', not wide, str(wide))
    # Text and controls of the changed slides stay on the screen; only a whole captured screen may scroll sideways.
    cut = []
    for sid in CHANGED:
        go(page, url.split('#')[0], sid)
        cut += page.evaluate("""(sid) => [].slice.call(document.querySelectorAll(
              '#' + sid + ' .lead, #' + sid + ' .cap, #' + sid + ' .tabh, #' + sid + ' .lp, #' + sid + ' .lv, #' + sid
              + ' [role=tab], #' + sid + ' .xtop'))
            .filter(e => e.offsetParent && e.getBoundingClientRect().right > innerWidth + 1)
            .map(e => sid + ' ' + e.className + ' ' + Math.round(e.getBoundingClientRect().right))""", sid)
    run.check(f'{width}x{height}: the changed slides\' words and controls stay on the screen', not cut, str(cut[:6]))
    if width > 760:
        run.check(f'{width}x{height}: the changed slides fit the screen\'s height', not tall, str(tall))
    page.set_viewport_size({'width': 1440, 'height': 900})


def readable(page, url, run):
    """Read closer on a whole terminal picture gives a readable size, at a phone's width and on both sides of 760px,
    and Whole screen gives the overview back (decision: plain-and-true-views)."""
    for width in (390, 759, 761):
        page.set_viewport_size({'width': width, 'height': 844})
        for sid in ('workspace-4', 'relay-tabs', 'pair'):
            go(page, url, sid)
            button = page.locator(f'#{sid} .near-b').filter(visible=True).first   # a hidden tab's is not the one
            if not button.count():
                run.check(f'{width}px {sid}: a terminal picture offers Read closer', False, 'no visible button')
                continue
            term = button.locator('xpath=ancestor::figure[1]').locator('.term').first
            before = float(style(term, 'fontSize').rstrip('px'))
            button.click()
            after = float(style(term, 'fontSize').rstrip('px'))
            button.click()
            back = float(style(term, 'fontSize').rstrip('px'))
            run.check(f'{width}px {sid}: Read closer gives readable detail and Whole screen the overview again',
                      after >= 10 and back == before, f'{before} -> {after} -> {back}')
    page.set_viewport_size({'width': 1440, 'height': 900})


def reading(page, url, run):
    """Read messages lays out every message of an animation whole, in order, with motion and with reduced motion."""
    for motion in ('no-preference', 'reduce'):
        page.emulate_media(reduced_motion=motion)
        for sid in ANIMATED:
            go(page, url, sid)
            page.locator(f'#{sid} .readall summary').click()
            page.wait_for_timeout(100)
            cut = page.evaluate("""(sid) => [].slice.call(document.querySelectorAll('#' + sid + ' .msg pre'))
                .filter(p => !p.offsetParent || p.scrollHeight > p.clientHeight + 1).length""", sid)
            total = page.locator(f'#{sid} .msg').count()
            run.check(f'{sid} ({motion}): Read messages shows every message whole', total > 0 and cut == 0,
                      f'{cut} of {total} cut or hidden')
            page.locator(f'#{sid} .readall summary').click()
    page.emulate_media(reduced_motion='no-preference')


def printing(page, url, run):
    page.goto(url + '#1')
    page.emulate_media(media='print')
    shown = page.evaluate("() => [].filter.call(document.querySelectorAll('.slide'), s => getComputedStyle(s).display !== 'none').length")
    total = page.evaluate("() => document.querySelectorAll('.slide').length")
    run.check('print: every slide is printed', shown == total, f'{shown} of {total}')
    page.emulate_media(media='screen')


def swipe(browser, url, run):
    """A swipe on a phone: a touch screen of 390x844 (a browser without one makes no touch events)."""
    context = browser.new_context(has_touch=True, viewport={'width': 390, 'height': 844})
    page = context.new_page()
    page.goto(url + '#2')
    page.wait_for_timeout(200)
    made = page.evaluate("""() => { try {
        const t = (x) => new Touch({identifier: 1, target: document.body, clientX: x, clientY: 300});
        document.dispatchEvent(new TouchEvent('touchstart', {touches: [t(300)], changedTouches: [t(300)]}));
        document.dispatchEvent(new TouchEvent('touchend', {touches: [], changedTouches: [t(100)]}));
        return true; } catch (e) { return String(e); } }""")
    if made is not True:
        run.skip('a swipe moves the slide', f'this browser makes no touch events here ({made})')
        context.close()
        return
    run.check('a swipe to the left on a phone moves to the next slide', slide_number(page) == '3')
    # A touch that starts inside a picture or a diagram is the picture's own; a second finger or a cancel ends a swipe.
    for case, script in (
            ('inside a picture', """const f = document.querySelector('.slide.on figure, .slide.on img, .slide.on svg');
                if (!f) return 'no picture';
                const t = (x) => new Touch({identifier: 1, target: f, clientX: x, clientY: 300});
                f.dispatchEvent(new TouchEvent('touchstart', {bubbles: true, touches: [t(300)], changedTouches: [t(300)]}));
                f.dispatchEvent(new TouchEvent('touchend', {bubbles: true, touches: [], changedTouches: [t(100)]}));"""),
            ('with a second finger', """const t = (id, x) => new Touch({identifier: id, target: document.body, clientX: x, clientY: 300});
                document.dispatchEvent(new TouchEvent('touchstart', {touches: [t(1, 300)], changedTouches: [t(1, 300)]}));
                document.dispatchEvent(new TouchEvent('touchmove', {touches: [t(1, 250), t(2, 200)], changedTouches: [t(2, 200)]}));
                document.dispatchEvent(new TouchEvent('touchend', {touches: [], changedTouches: [t(1, 100)]}));"""),
            ('after a cancel', """const t = (x) => new Touch({identifier: 1, target: document.body, clientX: x, clientY: 300});
                document.dispatchEvent(new TouchEvent('touchstart', {touches: [t(300)], changedTouches: [t(300)]}));
                document.dispatchEvent(new TouchEvent('touchcancel', {touches: [], changedTouches: [t(250)]}));
                document.dispatchEvent(new TouchEvent('touchend', {touches: [], changedTouches: [t(100)]}));""")):
        for slide in ('#5', '#3'):
            page.goto(url + slide)
            page.wait_for_timeout(150)
            before = slide_number(page)
            said = page.evaluate('() => {' + script + ' return true; }')
            if said is True:
                break
        if said is not True:
            run.skip(f'a touch {case} does not turn the slide', str(said))
            continue
        run.check(f'a touch {case} does not turn the slide', slide_number(page) == before)
    context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--browser', action='append', choices=('firefox', 'chromium'))
    args = parser.parse_args()
    from playwright.sync_api import sync_playwright
    url, failed = PAGE.as_uri(), 0
    with sync_playwright() as playwright:
        for name in args.browser or ('firefox', 'chromium'):
            browser = getattr(playwright, name).launch(headless=True)
            run = Run(name)
            print(f'{name:8} {browser.version}', flush=True)
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            problems = []
            page.on('pageerror', lambda error: problems.append(str(error)))
            page.on('console', lambda message: problems.append(message.text) if message.type == 'error' else None)
            for part in (deck_navigation, explorer, walks, live_dialogs, live_menus, tabs, readable, reading, printing):
                try:
                    part(page, url, run)
                except Exception as problem:   # noqa: BLE001 - a step that cannot run is a failure, said as such
                    run.check(f'{part.__name__} ran to its end', False, f'{type(problem).__name__}: {problem}'[:300])
            for width, height in ((1440, 900), (390, 844)):
                layout(page, url, run, width, height)
            swipe(browser, url, run)
            run.check('no script error and no console error', not problems, '; '.join(problems)[:300])
            failed += run.failed
            browser.close()
    print(f'browser_check: {failed} failure(s)')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
