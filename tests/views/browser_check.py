#!/usr/bin/env python3
"""The views deck in real browsers: every click and key path of docs/views/index.html, driven in headless Firefox (the
browser the deck is read in) and Chromium with Playwright. Not a suite of tests/run.py, which installs no browser;
run it by hand after a build, with no screen:

  env -u DISPLAY -u TMUX -u TMUX_PANE WAYLAND_DISPLAY=no-screen \\
      uvx --with playwright==1.63.0 python tests/views/browser_check.py [--browser firefox] [--browser chromium]

It checks Back, Next, the arrow keys and the slide number in the address; the menu explorer's places, rows, keys,
Back and path; both pairing walks; each live dialog of chapter 4 (a button rose under the pointer, a row grey under it,
a click and Up and Down moving the rose row, Enter and Choose opening the explorer, the Live / Photo switch, a
drop-down); each live menu (a row rose under the pointer or the keys, a click opening the explorer or saying what it
runs); the relay's tab strip (a click, Left and Right); Space on a button; the layout at 1440x900 and 390x844 (nothing
wider than the screen) and print. Colours are the ones views.json recorded from the menu and dialog styles, and rose is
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
CHAPTER_FOUR = ('buttons', 'hover', 'select', 'workspaces', 'needs-you', 'zenity')
LIVE_MENUS = ('plain-terminal', 'right-click', 'right-click-elsewhere')
CHANGED = CHAPTER_FOUR + LIVE_MENUS + ('relay-tabs', 'explorer', 'pair-path', 'four-path')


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
              xp.locator('.xstage .xl .row.sel').inner_text() == 'Pair four agents' and slide_number(page) == str(number))
    page.keyboard.press('ArrowUp')
    run.check('the explorer: Up moves it back', xp.locator('.xstage .xl .row.sel').inner_text() == 'Pair two agents')
    page.keyboard.press('ArrowDown')
    page.keyboard.press('Enter')
    run.check('the explorer: Enter opens the rose row', 'Four agents' in crumbs.inner_text())
    xp.locator('.xstage .xb button', has_text='Back').click()
    run.check('the explorer: Back goes one step back', crumbs.inner_text().endswith('Pairing agents'))
    button = xp.locator('.xstage .xb button', has_text='Choose')
    button.hover()
    run.check('the explorer: a button is rose under the pointer', same(style(button, 'color'), palette.ROLES['you']))
    xp.locator('.xcrumbs a', has_text='Right-click').click()
    run.check('the explorer: the path\'s first link goes back to the first list', xp.locator('.xstage .xm').count() == 1)
    xp.locator('.xstage .xm .row', has_text='Copy everything').click()
    run.check('the explorer: a row that acts shows what it does', xp.locator('.xstage .xt .xwhat').count() == 1)


def walks(page, url, run):
    for sid, picks in (('pair-path', 4), ('four-path', 5)):
        go(page, url, sid)
        xp = page.locator(f'#{sid} .xp')
        for _ in range(picks):
            xp.locator('.xnext').click()
            page.wait_for_timeout(800)
        run.check(f'the {sid} walk reaches its last step by Next', xp.locator('.xstage .xt').count() == 1,
                  xp.locator('.xcrumbs').inner_text())
        xp.locator('.xnext').click()
        page.wait_for_timeout(300)
        run.check(f'the {sid} walk ends on the running relay', xp.locator('.xstage figure.screen').count() == 1)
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
                box.focus()
                first = box.locator('.xl .row.sel').inner_text()
                page.keyboard.press('ArrowDown')
                moved = box.locator('.xl .row.sel').inner_text()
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
              == 'explorer' and 'Pairing agents' in crumbs and 'Four agents' in crumbs, crumbs)
    fresh(page, url, 'buttons')
    page.locator('#buttons figure.dlg.live').first.locator('.xb button', has_text='Choose').click()
    page.wait_for_timeout(200)
    crumbs = page.locator('#explorer .xcrumbs').inner_text()
    run.check('a live step: Choose opens the explorer at its rose row', page.locator('.slide.on').get_attribute('id')
              == 'explorer' and 'New conversation' in crumbs, crumbs)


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
    else:
        run.check('a swipe to the left on a phone moves to the next slide', slide_number(page) == '3')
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
            for part in (deck_navigation, explorer, walks, live_dialogs, live_menus, tabs, printing):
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
