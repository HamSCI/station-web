/**
 * Station ("/"), Science ("/science", "/science/<key>") and the framed
 * Contesting page.  Each page opens with a sentence the server built from
 * measured data (services/station_answer.py, sun_answer.py, science_list.py);
 * this file only draws.  Server strings reach the page as text, never markup.
 */
(function () {
    'use strict';

    const REFRESH_MS = 60000;
    // An old check gets a new one within about half a minute; look often
    // until it lands, then settle back to once a minute.
    const SOON_MS = 5000;
    const SOON_TRIES = 12;
    const SVG = 'http://www.w3.org/2000/svg';
    const $ = id => document.getElementById(id);

    // ── small DOM helpers ───────────────────────────────────────────────
    function el(tag, opts, ...kids) {
        const n = document.createElement(tag);
        const o = opts || {};
        if (o.cls) n.className = o.cls;
        if (o.text !== undefined && o.text !== null) n.textContent = String(o.text);
        Object.entries(o.attr || {}).forEach(([k, v]) => n.setAttribute(k, v));
        if (o.click) n.addEventListener('click', o.click);
        n.append(...kids.filter(Boolean));
        return n;
    }

    function svg(tag, attrs, text) {
        const n = document.createElementNS(SVG, tag);
        Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v));
        if (text !== undefined) n.textContent = text;
        return n;
    }

    function link(href, text) { return el('a', { text, attr: { href } }); }

    async function getJSON(url) {
        const r = await fetch(url);
        if (!r.ok) throw new Error(`${url} answered ${r.status}`);
        return r.json();
    }

    function ago(s) {
        if (s === null || s === undefined || !isFinite(s)) return 'at an unknown time';
        if (s < 90) return 'just now';
        const [n, w] = s < 5400 ? [s / 60, 'minute'] : s < 129600 ? [s / 3600, 'hour'] : [s / 86400, 'day'];
        const v = Math.round(n);
        return `${v} ${w}${v === 1 ? '' : 's'} ago`;
    }

    /** "14:05": UTC, no locale. */
    function hhmm(epoch) { return new Date(epoch * 1000).toISOString().slice(11, 16); }

    function bytes(n) {
        const v = Number(n);
        if (n === null || n === undefined || !isFinite(v)) return 'unknown';
        if (v >= 1e9) return `${(v / 1e9).toFixed(1)} GB`;
        return `${(v / 1e6).toFixed(v >= 1e7 ? 0 : 1)} MB`;
    }

    /** The command that shows the same thing in a terminal. */
    function cli(command) {
        return el('p', { cls: 'cli', text: 'In a terminal:' }, el('code', { text: command }));
    }

    const WORD = { ok: 'fine', attention: 'needs attention', watch: 'keep an eye on it',
                   none: '', unknown: 'not known', idle: '' };

    /** The state as a word, so it never rides on color alone. */
    function mark(state) {
        return WORD[state] ? el('span', { cls: `mark ${state}`, text: WORD[state] }) : null;
    }

    /** Folds keep their open or closed state when the page redraws. */
    const open = new Set((location.hash || '').slice(1).split(',').filter(Boolean));
    function fold(id, title, aside, ...kids) {
        const d = el('details', { attr: { id } },
            el('summary', null, el('b', { text: title }), el('span', { text: aside || '' })),
            el('div', null, ...kids));
        d.open = open.has(id);
        d.addEventListener('toggle', () => (d.open ? open.add(id) : open.delete(id)));
        return d;
    }

    function table(head, rows) {
        return el('div', { cls: 'scroll' }, el('table', null,
            el('thead', null, el('tr', null, ...head.map(h => el('th', { text: h })))),
            el('tbody', null, ...rows.map(r => el('tr', null,
                ...r.map(c => (c instanceof Node ? el('td', null, c) : el('td', { text: c }))))))));
    }

    function identity(id) {
        if (!id) return;
        $('callsign').textContent = id.callsign || 'Station';
        const v = id.sigmond && id.sigmond.local;
        $('where').textContent = [id.grid_square, v && `sigmond ${v}`].filter(Boolean).join(' · ');
    }

    function failed(host, err) {
        host.replaceChildren(el('h1', { text: 'This page can\'t reach the station.' }),
            el('p', { cls: 'age', text: `${err.message}.  It tries again every minute.` }));
    }

    /** Run ``draw`` now and again; it answers true to be asked again soon. */
    function repeat(draw) {
        let tries = 0;
        const step = async () => {
            const soon = await draw();
            tries = soon ? tries + 1 : 0;
            setTimeout(step, soon && tries <= SOON_TRIES ? SOON_MS : REFRESH_MS);
        };
        step();
    }

    // ── Station ─────────────────────────────────────────────────────────
    let wanted = null;          // the check time a "Check again" press must pass

    function problemCard(p, kind) {
        const doIt = p.fix ? cli(p.fix) : null;
        const more = p.id ? link(`/static/docs.html?root=checks&doc=${encodeURIComponent(p.id + '.md')}`,
                                 'What this means') : el('span');
        return el('div', { cls: `prob ${kind}` },
            el('div', null, el('h2', { text: p.title }), el('p', { text: p.what }),
                p.effect ? el('p', { cls: 'dim', text: p.effect }) : null, doIt), more);
    }

    async function checkAgain(ev) {
        const b = ev.currentTarget;
        b.disabled = true;
        b.textContent = 'Asking...';
        try {
            const r = await fetch('/api/status/check-now', { method: 'POST' });
            if (!r.ok) throw new Error(String(r.status));
            wanted = $('answer').dataset.checked || 'none';
            for (let i = 0; i < SOON_TRIES && wanted; i++) {
                await new Promise(ok => setTimeout(ok, SOON_MS));
                await drawStation();
            }
            wanted = null;
            drawStation();
        } catch (e) {
            b.textContent = 'This station can\'t check on request';
        }
    }

    function programs(rows) {
        const have = rows.filter(r => r.installed);
        const say = { match: 'matches', drift: 'differs', not_listed: 'not in the release',
                      no_manifest: 'no release to compare' };
        return fold('programs', 'Programs', `${have.length} installed`,
            table(['Program', 'Version', 'Release'], have.map(r =>
                [r.name, r.local || 'unknown', say[r.manifest_status] || r.manifest_status || 'unknown'])),
            cli('smd component list'));
    }

    function disk(st) {
        if (!st || !st.available) return fold('disk', 'Disk', 'not read yet', cli('smd storage status'));
        const worst = Math.max(...st.stores.map(s => Number(s.used_pct) || 0));
        return fold('disk', 'Disk', `fullest at ${worst.toFixed(0)} %`,
            table(['Store', 'Used', 'Size'], st.stores.map(s =>
                [s.name, `${(Number(s.used_pct) || 0).toFixed(0)} %`, bytes(s.capacity)])),
            table(['Program', 'Holds', 'Writes a day'], st.clients
                .filter(c => Number(c.held) > 0).sort((a, b) => b.held - a.held)
                .map(c => [c.client, bytes(c.held), bytes(c.rate_bytes_per_day)])),
            cli('smd storage status'));
    }

    function checks(stages) {
        const word = { ok: 'fine', wait: 'keep an eye on it', FAIL: 'needs attention', '--': 'not here' };
        const state = { ok: 'ok', wait: 'watch', FAIL: 'attention' };
        const rows = stages.flatMap(s => s.lines).map(l => [l.label,
            el('span', { cls: `mark ${state[l.mark] || 'none'}`, text: word[l.mark] || l.mark }), l.text]);
        return fold('check', 'Everything we check', `${rows.length} checks`,
            table(['Check', 'Result', 'What it found'], rows), cli('smd check'));
    }

    /** A new station's first job, above everything else. */
    function newStation(s) {
        return el('div', { cls: 'prob watch' },
            el('div', null, el('h2', { text: 'This station is new' }),
                el('p', { text: s.sentence })),
            el('a', { cls: 'btn', text: 'Set it up', attr: { href: '/setup' } }));
    }

    async function drawStation() {
        let d;
        try { d = await getJSON('/api/pages/station'); } catch (e) { failed($('answer'), e); return false; }
        identity(d.identity);
        if (wanted && (d.checked_at || 'none') !== wanted) wanted = null;
        const waiting = d.stale || !d.checked_at || !!wanted;
        const a = $('answer');
        a.dataset.checked = d.checked_at || 'none';
        a.replaceChildren(el('h1', { text: d.sentence.text }),
            el('p', { cls: 'age', text: [d.sentence.detail, d.stale || !d.checked_at ? '' : `Checked ${ago(d.age_s)}.`,
                waiting ? 'A new check is on its way, and takes about half a minute.' : '']
                .filter(Boolean).join('  ') }),
            el('div', { cls: 'acts' }, waiting ? null
                : el('button', { text: 'Check again', attr: { type: 'button' }, click: checkAgain })));
        $('problems').replaceChildren(d.setup && d.setup.new_station ? newStation(d.setup) : '',
                                      ...d.faults.map(p => problemCard(p, 'attention')),
                                      ...d.watch.map(p => problemCard(p, 'watch')));
        $('strips').replaceChildren(...d.lines.map(l => el('div', null,
            l.href ? el('b', null, link(l.href, l.name)) : el('b', { text: l.name }),
            el('span', { text: l.text + ' ' }), mark(l.state))));
        $('strips').querySelectorAll('a[href="#disk"]').forEach(n => n.addEventListener('click',
            () => { $('disk').open = true; }));
        $('folds').replaceChildren(checks(d.stages), programs(d.rows), disk(d.storage),
            fold('older', 'The older pages', 'until this page holds all they do',
                el('ul', { cls: 'fold-list' },
                    el('li', null, link('/path', 'Data path, where each client\'s data stands')),
                    el('li', null, link('/setup', 'Setup, the four steps of a new station')),
                    el('li', null, link('/static/home.html', 'Station, with viewers and versions')),
                    el('li', null, link('/check', 'Check, with configuration rules')),
                    el('li', null, link('/static/index.html', 'Status of the timing data')))));
        return waiting;
    }

    // ── Setup: a new station's four steps ───────────────────────────────
    const FOUND = { ok: 'works', wait: 'not yet', FAIL: 'needs attention', '--': 'not here' };
    const STATE = { ok: 'ok', wait: 'watch', FAIL: 'attention', '--': 'none' };

    function found(m) {
        return el('span', { cls: `mark ${STATE[m] || 'none'}`, text: FOUND[m] || m });
    }

    function step(n, title, state, ...kids) {
        return el('section', { cls: 'part', attr: { id: `step${n}` } },
            el('h2', null, `${n}. ${title} `, state ? found(state) : null), ...kids);
    }

    function found_table(lines) {
        return table(['', 'Result', 'What the station found'], lines.map(l => [l.label, found(l.mark),
            el('span', null, l.text, l.fix ? cli(l.fix) : null)]));
    }

    function list(items) {
        return el('ul', { cls: 'fold-list' }, ...items.map(t => el('li', { text: t })));
    }

    function configureStep(d) {
        const c = d.configure, by = c.confirmed;
        return step(1, 'Who and where this station is', c.state,
            table(['', 'This station says', 'It came from'], c.facts.map(f =>
                [f.name, f.value || 'not set', f.from])),
            c.problems.length ? el('div', null, el('p', { cls: 'warn', text: 'Fix this first:' }),
                                   list(c.problems)) : null,
            by ? el('p', { cls: 'age', text: `Confirmed at ${by.at}.` })
               : d.new_station && !c.problems.length
                   ? el('div', null, el('p', { cls: 'age', text: 'If all of this is right, say so.  The station then starts ' +
                       'keeping what it decodes.  It still sends nothing.' }), cli(c.command)) : null,
            ...c.facts.filter(f => f.command && f.command.startsWith('smd '))
                .map(f => el('div', { cls: 'say' }, el('p', { cls: 'note', text: `To set the ${f.name}:` }), cli(f.command))),
            c.redo_on_host ? el('p', { cls: 'note say', text: 'Is something wrong?  At the station\'s own screen, log in and ' +
                       'choose to change its settings, or type sigmond-setup --reconfigure.' })
                 : el('p', { cls: 'note say', text: 'Is something wrong?  Ask the person who helps you with this station.' }));
    }

    function uploadsStep(d) {
        const u = d.uploads, on = d.switch.state === 'upload';
        const when = x => (on ? (x.arrived ? `arrived ${x.arrived}` : 'nothing yet') : 'waits for you');
        const kids = [table(['What', 'Goes to', on ? 'Last arrival' : 'Now'],
            u.destinations.map(x => [x.what, x.where, when(x)]))];
        if (on) {
            kids.unshift(el('p', { cls: 'age', text: 'This station sends its data.  Spots take up to 30 minutes ' +
                'to arrive the first time.  Data for PSWS goes once a day, after midnight UTC.' }));
        } else if (u.blocked.length) {
            kids.unshift(el('p', { cls: 'age', text: 'Not ready to send.  First:' }), list(u.blocked));
        } else {
            kids.unshift(el('p', { cls: 'age', text: 'Nothing has left this station yet, except its own health report.  ' +
                'You decide when that changes.  What it has stored so far goes too.' }));
            if (u.doubts.length) {
                kids.push(el('p', { cls: 'age', text: `Look again at these before you decide: ${u.doubts.join(', ')}.  ` +
                    'They don\'t stop you.' }));
            }
            kids.push(el('p', { cls: 'age', text: 'To start sending:' }), cli(u.command),
                el('p', { cls: 'note say', text: 'Not ready?  Do nothing.  The station keeps recording, and you can come back.  ' +
                    'It drops the oldest spots in time, so don\'t leave it for weeks.' }));
        }
        return step(4, on ? 'Uploads' : 'Decide about sending', null, ...kids);
    }

    async function drawSetup() {
        let d;
        try { d = await getJSON('/api/pages/setup'); } catch (e) { failed($('answer'), e); return false; }
        identity(d.identity);
        $('answer').replaceChildren(el('h1', { text: d.sentence }),
            el('p', { cls: 'age', text: d.available
                ? `Looked ${ago(d.age_s)}.  This page keeps looking while it stays open.` : d.detail }),
            d.available && d.configure.redo_on_host ? el('p', { cls: 'note', text: 'This page gives commands to type.  ' +
                'At the station\'s own screen, type sigmond-vm and a space before each one that starts with smd.' }) : '');
        $('steps').replaceChildren(...(d.available ? [configureStep(d),
            step(2, 'Sensors', d.sensors.state, found_table(d.sensors.lines)),
            step(3, 'Data in this station\'s own store', d.data.state, found_table(d.data.lines),
                el('p', { cls: 'note say', text: 'These lines say that recent data arrived under the right name.  ' +
                    'They don\'t judge its scientific quality.' })),
            uploadsStep(d),
            el('div', { cls: 'say' }, el('p', { cls: 'note', text: 'To see these four steps in a terminal:' }),
                cli('smd setup'))] : []));
        return true;
    }

    // ── Data path: where did my data stop? ──────────────────────────────
    const PATH_WORD = { yes: 'yes', no: 'no', wait: 'waiting', unknown: 'not known', unused: 'not used', blocked: '–' };
    const PATH_STATE = { yes: 'ok', no: 'attention', wait: 'watch' };
    const STEP_NAME = { received: 'Received', decoded: 'Decoded', stored: 'Stored', sent: 'Sent', arrived: 'Arrived' };

    function pathCell(c) {
        const s = PATH_STATE[c.state] || 'none';
        return el('span', { cls: `mark ${s}` }, el('span', { cls: 'bar', attr: { 'aria-hidden': 'true' } }),
            PATH_WORD[c.state] + (c.lost ? ', with loss' : ''));
    }

    function pathTable(d) {
        const t = table(['', ...d.steps.map(s => STEP_NAME[s])],
            d.rows.map(r => [r.label, ...d.steps.map(s => pathCell(r.cells[s]))]));
        t.classList.add('path');
        return t;
    }

    function pathEvidence(r, steps) {
        return el('div', null, table(['Step', '', 'What the station found'], steps.map(s => [STEP_NAME[s],
            el('span', { cls: `mark ${PATH_STATE[r.cells[s].state] || 'none'}`, text: PATH_WORD[r.cells[s].state] }),
            el('span', null, r.cells[s].text, r.cells[s].fix ? cli(r.cells[s].fix) : null)])),
            r.usual ? el('p', { cls: 'note say', text: `${r.usual.text}.` }) : null);
    }

    const PATH_FOOT = 'Arrived means that the file stands whole in your PSWS upload directory, or that the ' +
        'wsprdaemon.org gateway logged it.  Nobody tells a station what the archives beyond them hold.  ' +
        'Not known means that nobody counts that step yet.';

    async function drawPath() {
        let d;
        try { d = await getJSON('/api/pages/path'); } catch (e) { failed($('answer'), e); return false; }
        identity(d.identity);
        $('answer').replaceChildren(el('h1', { text: d.sentence }),
            el('p', { cls: 'age', text: d.available ? `Looked ${ago(d.age_s)}.  Read a row from the left: ` +
                'the first "no" shows where the data stopped.' : d.detail }));
        if (!d.available) { $('path').replaceChildren(); return true; }
        const first = !$('path').childElementCount;
        if (first) d.rows.filter(r => r.stopped).forEach(r => open.add(`path-${r.client}`));
        const m = d.machine;
        const lost = m && m.lost.map(x => `${String(x.count).replace(/\B(?=(\d{3})+$)/g, ',')} ${x.what}`).join('; ');
        $('path').replaceChildren(pathTable(d), el('p', { cls: 'note say', text: PATH_FOOT }),
            el('h2', { text: 'The evidence', attr: { style: 'margin-top:32px' } }),
            ...d.rows.map(r => fold(`path-${r.client}`, r.label,
                r.stopped ? `stopped at ${STEP_NAME[r.stopped]}` : '', pathEvidence(r, d.steps))),
            m ? el('p', { cls: 'say', text: `This computer in the last hour (${m.minutes} minutes on record): ` +
                `${lost || 'nothing lost'}.` }) : '',
            ...d.given_up.map(g => el('p', { cls: 'say', text: `${g.label}: the uploader gave up on ${g.uploads} ` +
                `${g.uploads === 1 ? 'upload' : 'uploads'}, the last on ${String(g.newest || '').slice(0, 10)}.` })),
            cli('smd path'));
        return d.age_s > 90;
    }

    /** One client's rows on its own page; nothing when sigmond can't say. */
    function pathPart(d) {
        if (!d || !d.available || !d.rows.length) return [];
        return [el('h3', { text: 'Where its data stands', attr: { style: 'margin-top:24px' } }), pathTable(d),
            ...d.rows.flatMap(r => d.steps.filter(s => r.cells[s].state === 'no').map(s =>
                el('p', { cls: 'say', text: `${r.label}, ${STEP_NAME[s].toLowerCase()}: ${r.cells[s].text}` }))),
            el('p', { cls: 'say' }, link('/path', 'The evidence for each step'))];
    }

    // ── Science ─────────────────────────────────────────────────────────
    const PATH_KEYS = ['wspr', 'ft8', 'chirps', 'hfdl', 'vtec', 'magnetometer', 'grape'];
    const key = decodeURIComponent((location.pathname.match(/^\/science\/([^/]+)/) || [])[1] || '');

    function sidebar(groups) {
        const list = $('sidelist'), pick = $('sidepick');
        const current = k => (k === key ? { href: k ? `/science/${k}` : '/science', 'aria-current': 'page' }
                                        : { href: k ? `/science/${k}` : '/science' });
        list.replaceChildren(el('a', { text: 'Overview', attr: current('') }),
            ...groups.flatMap(g => [el('h3', { text: g.group }),
                ...g.pages.map(p => el('a', { text: p.title, attr: current(p.key) }))]));
        const opt = (value, text) => {
            const o = el('option', { text, attr: { value } });
            o.selected = value === (key ? `/science/${key}` : '/science');
            return o;
        };
        pick.replaceChildren(opt('/science', 'Overview'), ...groups.map(g => el('optgroup',
            { attr: { label: g.group } }, ...g.pages.map(p => opt(`/science/${p.key}`, p.title)))));
        pick.onchange = () => { location.href = pick.value; };
    }

    /** X-rays over the last hours, on the A-B-C-M-X scale (each a factor of ten). */
    function xrayChart(points) {
        const W = 400, H = 190, L = 24, R = 6, T = 18, B = 24;
        const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img',
                               'aria-label': 'X-rays from the Sun, by class' });
        const t0 = points[0][0], t1 = points[points.length - 1][0];
        const x = t => L + (t1 > t0 ? (t - t0) / (t1 - t0) : 0) * (W - L - R);
        const y = v => T + (1 - (Math.min(-3, Math.max(-8, Math.log10(Math.max(v, 1e-9)))) + 8) / 5) * (H - T - B);
        ['A', 'B', 'C', 'M', 'X'].forEach((c, i) => {
            const at = y(Math.pow(10, -8 + i));
            s.append(svg('line', { x1: L, x2: W - R, y1: at, y2: at, stroke: 'var(--rule)' }),
                     svg('text', { x: 4, y: at - 5 }, c));
        });
        for (let t = Math.ceil(t0 / 7200) * 7200; t <= t1; t += 7200) {
            if (x(t) < W - 36) s.append(svg('text', { x: x(t), y: H - 6 }, hhmm(t)));
        }
        // A gap longer than 15 minutes stays a gap.
        let path = '';
        points.forEach((p, i) => {
            const cut = i === 0 || p[0] - points[i - 1][0] > 900;
            path += `${cut ? 'M' : 'L'}${x(p[0]).toFixed(1)} ${y(p[1]).toFixed(1)}`;
        });
        s.append(svg('path', { d: path, fill: 'none', stroke: 'var(--blue)', 'stroke-width': 2.5,
                               'stroke-linejoin': 'round' }));
        return s;
    }

    /** Kp, one bar for each three hours. */
    function kpChart(bars) {
        const W = 400, H = 190, L = 24, R = 6, T = 18, B = 24;
        const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Kp for each three hours' });
        const y = v => T + (1 - Math.min(9, Math.max(0, v)) / 9) * (H - T - B);
        [[0, '0'], [5, '5'], [9, '9']].forEach(([v, text]) => s.append(
            svg('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: 'var(--rule)' }),
            svg('text', { x: 4, y: y(v) + 4 }, text)));
        const w = (W - L - R) / bars.length;
        bars.forEach(([t, v], i) => {
            const storm = v >= 5, x = L + i * w + 3;
            const r = svg('rect', { x, y: Math.min(y(v), H - B - 1), width: Math.max(2, w - 6),
                height: Math.max(1, H - B - y(v)), fill: storm ? 'var(--red)' : 'var(--blue)' });
            r.append(svg('title', {}, `${hhmm(t)} UTC: Kp ${v.toFixed(1)}`));
            s.append(r, svg('text', { x: x + (w - 6) / 2, y: y(v) - 5, 'text-anchor': 'middle' }, v.toFixed(1)));
            if (i % 2 === 0) s.append(svg('text', { x, y: H - 6 }, hhmm(t)));
        });
        return s;
    }

    function sunPart(sun) {
        const box = el('div', null, el('h1', { text: sun.sentence.text }));
        if (sun.sentence.detail) box.append(el('p', { cls: 'age', text: sun.sentence.detail }));
        if (sun.readings.length) {
            box.append(el('div', { cls: 'readings', attr: { style: 'margin-top:24px' } },
                ...sun.readings.map(r => el('div', { cls: r.old ? 'old' : '' },
                    el('span', { text: r.name }), el('b', { text: r.value }), el('span', { text: r.note }),
                    el('span', { cls: 'when', text: (r.old ? 'Old: ' : '') + ago(r.age_s) })))));
        }
        if (sun.scales.rows.length) {
            const up = sun.scales.rows.filter(r => r.level > 0);
            box.append(el('p', { cls: 'age', text: (up.length
                ? `NOAA reports ${up.map(r => `${r.scale}${r.level}, ${r.name}`).join('; ')}.`
                : 'NOAA reports no radio blackouts, radiation storms or geomagnetic storms.') +
                (sun.scales.old ? `  That report is old: ${ago(sun.scales.age_s)}.` : '') }));
        }
        const charts = [];
        if (sun.xray.length > 1) {
            const h = Math.round((sun.xray[sun.xray.length - 1][0] - sun.xray[0][0]) / 3600);
            charts.push(el('div', { cls: 'panel' },
                el('h3', { text: `X-rays, last ${h} hours (UTC)` }), xrayChart(sun.xray)));
        }
        if (sun.kp.length) {
            charts.push(el('div', { cls: 'panel' }, el('h3', { text: 'Kp, last 24 hours (UTC)' }), kpChart(sun.kp)));
        }
        if (charts.length) box.append(el('div', { cls: 'charts' }, ...charts));
        if (sun.source) box.append(el('p', { cls: 'note', attr: { style: 'margin-top:10px' }, text: `Source: ${sun.source}.` }));
        return box;
    }

    function checkAge(d) {
        if (!d.checked_at) return 'This station hasn\'t checked its programs yet.';
        return `The lines below come from a check made ${ago(d.age_s)}.` +
               (d.stale ? '  A new one is on its way.' : '');
    }

    function overview(d) {
        const box = el('div', { cls: 'front' });
        box.append(el('p', { cls: 'age', text: checkAge(d) }));
        d.groups.forEach(g => box.append(el('h2', { text: g.group }), ...g.pages.map(p =>
            el('a', { attr: { href: `/science/${p.key}` } }, el('b', { text: p.title }),
                el('span', { text: p.say.text + ' ' },
                    ['attention', 'watch'].includes(p.say.state) ? mark(p.say.state) : null)))));
        return box;
    }

    // ── Now: a client's live rows, as `smd watch` prints them ───────────
    const LIVE_MS = 5000;
    const LIVE_ROWS = 60;       // older blocks join the table up to this many rows
    const LIVE_BLOCKS = 20;
    const NAMES = { mhz: 'MHz', sweep_khz_s: 'Sweep (kHz/s)' };
    const UNITS = { db: 'dB', s: 's', ms: 'ms', hz: 'Hz', dbm: 'dBm', nt: 'nT', c: '°C' };
    const WORDS = { snr: 'SNR', dt: 'DT' };

    /** "delay_ms" reads "Delay (ms)".  A column nobody named still reads. */
    function columnName(k) {
        if (NAMES[k]) return NAMES[k];
        const parts = k.split('_');
        const unit = parts.length > 1 && UNITS[parts[parts.length - 1]];
        const base = (unit ? parts.slice(0, -1) : parts).join(' ');
        const word = WORDS[base] || (base.length === 1 ? base.toUpperCase()
            : base.charAt(0).toUpperCase() + base.slice(1));
        return unit ? `${word} (${unit})` : word;
    }

    /** Numbers in one column share their decimals, so the points line up. */
    function liveTable(rows) {
        const keys = [...new Set(rows.flatMap(r => Object.keys(r)))];
        const isNum = k => rows.some(r => typeof r[k] === 'number');
        const places = {};
        keys.filter(isNum).forEach(k => {
            places[k] = Math.max(...rows.map(r => (typeof r[k] === 'number'
                ? (String(r[k]).split('.')[1] || '').length : 0)));
        });
        const cell = (r, k) => {
            const v = r[k];
            if (v === null || v === undefined || v === '') return '';
            return typeof v === 'number' ? v.toFixed(places[k]) : String(v);
        };
        const cls = k => (isNum(k) ? 'num' : '');
        return el('div', { cls: 'scroll live' }, el('table', null,
            el('thead', null, el('tr', null, ...keys.map(k => el('th', { text: columnName(k), cls: cls(k) })))),
            el('tbody', null, ...rows.map(r => el('tr', null,
                ...keys.map(k => el('td', { text: cell(r, k), cls: cls(k) })))))));
    }

    function picker(label, options, value, change) {
        const s = el('select', { attr: { 'aria-label': label } },
            ...options.map(([v, t]) => el('option', { text: t, attr: { value: v } })));
        s.value = value;
        s.addEventListener('change', () => change(s.value));
        return el('label', { cls: 'pick' }, el('span', { text: label }), s);
    }

    /** One watch on the page.  The feed always runs `-v`; the controls choose
     *  from its rows here, by the command's own rules, so two readers can
     *  look at the same watch in two ways. */
    function liveWatch(name, titled) {
        const host = el('section', { cls: 'watch' });
        const title = el('h3');
        const controls = el('div', { cls: 'picks' });
        const body = el('div', null, el('p', { cls: 'dim', text: 'Asking the station...' }));
        const command = el('div');
        host.append(...(titled ? [title] : []), controls, body, command);
        let blocks = [];
        let info = null;
        let asked = Date.now();
        let drawn = '';
        const pick = { band: '', n: '5', receiver: '' };

        function chosen(b) {
            const seen = {};
            const all = (b.rows || []).filter(r => !pick.band || r.band === pick.band);
            const kept = pick.n === 'all' ? all : all.filter(r => {
                const k = info.per.map(p => r[p]).join('|');
                seen[k] = (seen[k] || 0) + 1;
                return seen[k] <= Number(pick.n);
            });
            const whole = pick.band ? (b.bands || {})[pick.band] || 0
                : (b.rows || []).length + (b.more || 0);
            return { rows: kept.map(r => ('time' in r ? r : { time: b.time, ...r })),
                     left: Math.max(0, whole - kept.length) };
        }

        function cliText() {
            const say = [info.command];
            if (pick.receiver) say.push('--receiver', pick.receiver);
            if (pick.band) say.push('--band', pick.band);
            if (pick.n === 'all') say.push('-v');
            else if (pick.n !== '0') say.push(pick.n);
            return say.join(' ');
        }

        function drawControls() {
            const bands = [...new Set(blocks.flatMap(b => Object.keys(b.bands || {})).concat(pick.band || []))]
                .sort((a, b) => parseInt(b, 10) - parseInt(a, 10));
            const rx = [...new Set(blocks.map(b => b.receiver).filter(Boolean).concat(pick.receiver || []))].sort();
            const want = JSON.stringify([bands, rx]);
            if (want === drawn) return;         // an open menu stays open
            drawn = want;
            const set = k => v => {
                pick[k] = v;
                // The command has no counts for one band alone: with --band it
                // lists spots.  So the page offers one or the other.
                if (pick.band && pick.n === '0') {
                    if (k === 'band') pick.n = 'all'; else pick.band = '';
                    drawn = '';
                    drawControls();
                }
                drawBody();
            };
            const each = info.each ? ` ${info.each}` : '';
            controls.replaceChildren(...[
                rx.length > 1 ? picker('Receiver', [['', 'All'], ...rx.map(r => [r, r])], pick.receiver, set('receiver')) : null,
                info.band ? picker('Band', [['', 'All bands'], ...bands.map(b => [b, b])], pick.band, set('band')) : null,
                picker('Show', [['0', 'Counts only'], ['5', `First 5${each}`], ['20', `First 20${each}`],
                                ['all', 'Everything']], pick.n, set('n')),
            ].filter(Boolean));
        }

        function counts(b) {
            if (pick.band) return `${pick.band}: ${(b.bands || {})[pick.band] || 0}`;
            const parts = Object.entries(b.summary || {}).map(([k, v]) => `${k} ${v}`);
            return parts.join(', ');
        }

        function drawBody() {
            const mine = blocks.filter(b => !pick.receiver || b.receiver === pick.receiver);
            command.replaceChildren(cli(cliText()));
            if (!mine.length) return;
            const kids = [];
            const alert = mine[0].alert;
            if (alert) kids.push(el('p', { cls: 'warn', text: alert }));
            const latest = mine[0];
            kids.push(el('p', { cls: 'latest' }, el('b', { text: `${latest.time.replace(/,/g, ', ')} UTC` }),
                el('span', { text: `  ${counts(latest)}` })));
            const bands = Object.entries(latest.bands || {});
            if (bands.length && !pick.band) {
                kids.push(el('p', { cls: 'dim', text: bands.map(([b, n]) => `${b}: ${n}`).join('   ') }));
            }
            if (pick.n !== '0') {
                let rows = [];
                let left = 0;
                for (const b of mine) {
                    const c = chosen(b);
                    if (rows.length && rows.length + c.rows.length > LIVE_ROWS) break;
                    rows = rows.concat(c.rows);
                    left += c.left;
                }
                kids.push(rows.length ? liveTable(rows)
                    : el('p', { cls: 'dim', text: pick.band ? `Nothing on ${pick.band} in these minutes.`
                        : 'Nothing heard in these minutes.' }));
                if (rows.length && left) {
                    kids.push(el('p', { cls: 'note', text: `${left} more came in the same minutes.${
                        pick.n === 'all' ? '' : '  "Everything" shows them.'}` }));
                }
            }
            if (mine.length > 1) {
                kids.push(fold(`earlier-${name}`, 'Counts before this', `${mine.length - 1} ${mine.length === 2 ? 'line' : 'lines'}`,
                    el('ul', { cls: 'fold-list' }, ...mine.slice(1).map(b => el('li', {
                        text: `${b.time}  ${pick.receiver || !b.receiver ? '' : `${b.receiver}  `}${counts(b)}` })))));
            }
            body.replaceChildren(...kids);
        }

        function say(text) { if (!blocks.length) body.replaceChildren(el('p', { cls: 'dim', text })); }

        async function step() {
            if (document.hidden) { asked = Date.now(); return; }   // nobody looks: let the watch end
            const since = blocks.length ? blocks[0].at : 0;
            let d;
            try {
                const r = await fetch(`/api/pages/watch/${name}?since=${since}`, { method: 'POST' });
                if (!r.ok) throw new Error(String(r.status));
                d = await r.json();
            } catch (e) {
                body.replaceChildren(el('p', { cls: 'warn', text: 'The station stopped answering.  This page keeps asking.' }));
                return;
            }
            const first = !info;
            info = d;
            title.textContent = d.title;
            if (d.state === 'off') {
                say('This station has no live feed yet.  A terminal shows the same rows.');
                command.replaceChildren(cli(d.command));
                return;
            }
            const fresh = d.blocks.length > 0;
            blocks = d.blocks.concat(blocks).slice(0, LIVE_BLOCKS);
            if (first || fresh) { drawControls(); drawBody(); }
            if (d.error) {
                body.replaceChildren(el('p', { cls: 'warn', text: `The watch stopped: ${d.error}` }));
            } else if (d.state === 'waiting' && Date.now() - asked > 30000) {
                body.replaceChildren(el('p', { cls: 'warn', text: 'The live feed doesn\'t answer.  A terminal still shows the rows.' }));
            } else if (d.state === 'on') {
                asked = Date.now();
                say('Listening.  The first rows come within half a minute.');
                if (!fresh && blocks.length && body.querySelector(':scope > .warn:only-child')) drawBody();
            }
        }
        step();
        setInterval(step, LIVE_MS);
        document.addEventListener('visibilitychange', () => { if (!document.hidden) step(); });
        return host;
    }

    // ── Timing ──────────────────────────────────────────────────────────
    /** "0.99 ms", "4.0 µs", "33 ns": three figures at most, in the unit that reads best. */
    function span(ms) {
        if (ms === null || ms === undefined) return 'not known';
        const a = Math.abs(ms);
        const [v, u] = a >= 1000 ? [ms / 1000, 's'] : a >= 1 ? [ms, 'ms'] : a >= 0.001 ? [ms * 1000, 'µs'] : [ms * 1e6, 'ns'];
        return `${v.toFixed(Math.abs(v) >= 10 || v === 0 ? 0 : 1).replace('-', '\u2212')} ${u}`;
    }

    /** Drawn at the size it shows, so a phone's labels stay readable. */
    function chartWidth() { return Math.max(320, Math.min(840, $('main').clientWidth - (innerWidth > 800 ? 320 : 32))); }

    /** Each clock's bar: where it puts the time, and twice its stated doubt. */
    function clockChart(rows) {
        const W = chartWidth(), L = 34, R = 30, ROW = 46, H = rows.length * ROW + 34;
        const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img',
                               'aria-label': 'Where each clock puts the time, with its doubt' });
        const far = Math.max(...rows.map(r => Math.abs(r.offset_ms) + 2 * r.sigma_ms)) * 1.08;
        const step = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000]
            .find(v => far / v <= (W < 500 ? 2.5 : 4.5)) || far / 4;
        const x = v => L + (v / far + 1) / 2 * (W - L - R);
        for (let k = -Math.floor(far / step); k <= far / step; k++) {
            s.append(svg('line', { x1: x(k * step), x2: x(k * step), y1: 6, y2: H - 26,
                                   stroke: k ? 'var(--rule)' : 'var(--dim)' }),
                     svg('text', { x: x(k * step), y: H - 6, 'text-anchor': 'middle' },
                         k ? `${k > 0 ? '+' : ''}${span(k * step)}` : '0'));
        }
        rows.forEach((r, i) => {
            const y = 8 + i * ROW + ROW / 2 - 4, half = 2 * r.sigma_ms;
            const a = x(r.offset_ms - half), b = x(r.offset_ms + half);
            const g = svg('g', {});
            g.append(svg('title', {}, `${r.tier}: ${span(r.offset_ms)}, give or take ${span(half)}`),
                svg('rect', { x: 0, y: y - ROW / 2, width: W, height: ROW, fill: 'transparent' }),
                svg('text', { x: 4, y: y + 5, class: 'name' }, r.tier),
                svg('rect', { x: Math.min(a, x(r.offset_ms) - 1.5), y: y - 7, width: Math.max(3, b - a), height: 14, rx: 4,
                    fill: r.role === 'in use' ? 'var(--ok)' : 'var(--blue)', 'fill-opacity': b - a < 8 ? 1 : 0.45 }),
                svg('circle', { cx: x(r.offset_ms), cy: y, r: 5, stroke: 'var(--bg)', 'stroke-width': 2,
                    fill: r.role === 'in use' ? 'var(--ok)' : 'var(--blue)' }));
            s.append(g);
        });
        return s;
    }

    /** The doubt over a period, on a log scale: it runs from microseconds to
     *  milliseconds when the clock in use changes. */
    function doubtChart(d, say) {
        const W = chartWidth(), H = 230, L = 62, R = 12, T = 22, B = 26;
        const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'How far off our times could be, over the period' });
        const pts = d.points.filter(p => p[1] > 0);
        const lo = Math.floor(Math.log10(Math.min(...pts.map(p => p[1]))) - 0.05);
        const hi = Math.max(lo + 1, Math.ceil(Math.log10(Math.max(...pts.map(p => p[1]))) + 0.05));
        const x = t => L + (t - d.start) / (d.end - d.start) * (W - L - R);
        const y = v => T + (hi - Math.log10(v)) / (hi - lo) * (H - T - B);
        for (let k = lo; k <= hi; k++) {
            s.append(svg('line', { x1: L, x2: W - R, y1: y(10 ** k), y2: y(10 ** k), stroke: 'var(--rule)' }),
                     svg('text', { x: 0, y: y(10 ** k) + 4 }, span(10 ** k).replace('.0', '')));
        }
        const hours = (d.end - d.start) / 3600;
        const tick = (hours <= 6 ? 3600 : hours <= 24 ? 10800 : 86400) * (W < 500 ? 2 : 1);
        for (let t = Math.ceil(d.start / tick) * tick; t <= d.end; t += tick) {
            if (x(t) > W - 40) break;
            s.append(svg('text', { x: x(t), y: H - 6 }, tick < 80000 ? hhmm(t) : new Date(t * 1000).toISOString().slice(5, 10)));
        }
        const usual = Object.entries(d.share).sort((a, b) => b[1] - a[1])[0][0];
        const gap = Math.max(300, 3 * (d.end - d.start) / 1500);
        let path = '', before = null, shown = -99;
        d.points.forEach(p => {
            if (!(p[1] > 0)) { before = null; return; }
            const cut = !before || p[0] - before[0] > gap;
            // Mark only where another clock stepped in for the usual one.
            if (p[2] !== usual && (!before || before[2] !== p[2])) {
                s.append(svg('line', { x1: x(p[0]), x2: x(p[0]), y1: T, y2: H - B, stroke: 'var(--dim)', 'stroke-dasharray': '2 4' }));
                if (x(p[0]) - shown > 24) {
                    s.append(svg('text', { x: x(p[0]), y: 13, class: 'name', 'text-anchor': 'middle' }, p[2]));
                    shown = x(p[0]);
                }
            }
            path += `${cut ? 'M' : 'L'}${x(p[0]).toFixed(1)} ${y(p[1]).toFixed(1)}`;
            before = p;
        });
        s.append(svg('path', { d: path, fill: 'none', stroke: 'var(--blue)', 'stroke-width': 2, 'stroke-linejoin': 'round' }));
        const hair = svg('line', { y1: T, y2: H - B, stroke: 'var(--ink)', visibility: 'hidden' });
        s.append(hair);
        s.addEventListener('pointermove', ev => {
            const box = s.getBoundingClientRect();
            const t = d.start + ((ev.clientX - box.left) / box.width * W - L) / (W - L - R) * (d.end - d.start);
            const p = pts.reduce((a, b) => (Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a));
            hair.setAttribute('x1', x(p[0])); hair.setAttribute('x2', x(p[0]));
            hair.setAttribute('visibility', 'visible');
            say(`${new Date(p[0] * 1000).toISOString().slice(5, 16).replace('T', ' ')} UTC: ${p[2]}, could be off by ${span(p[1])}`);
        });
        s.addEventListener('pointerleave', () => { hair.setAttribute('visibility', 'hidden'); say(''); });
        return s;
    }

    /** The period keeps its place while the page around it redraws. */
    function periodPart() {
        const body = el('div'), note = el('p', { cls: 'note readout' });
        let period = '24h';
        const buttons = [['6h', '6 hours'], ['24h', '24 hours'], ['7d', '7 days']].map(([k, t]) => {
            const b = el('button', { text: t, attr: { type: 'button', 'aria-pressed': String(k === period) } });
            b.addEventListener('click', () => {
                period = k;
                buttons.forEach(o => o.setAttribute('aria-pressed', String(o === b)));
                load();
            });
            return b;
        });
        async function load() {
            const want = period;
            let d;
            try { d = await getJSON(`/api/pages/timing/${want}`); } catch (e) { d = { points: [], reason: e.message }; }
            if (want !== period) return;
            if (d.points.filter(p => p[1] > 0).length < 2) {
                body.replaceChildren(el('p', { cls: 'dim', text: `No record of this period.  ${d.reason || ''}` }));
                return;
            }
            const say = d.changes.map(c => [`${c.time.slice(5, 16).replace('T', ' ')}`, c.from || 'none', c.to || 'none']).reverse();
            const pct = v => (v > 0.999 && v < 1 ? 'over 99.9' : v < 0.001 ? 'under 0.1' : (100 * v).toFixed(v < 1 && (v > 0.9 || v < 0.1) ? 1 : 0));
            const held = Object.entries(d.share).sort((a, b) => b[1] - a[1]).map(([t, v]) => `${t} ${pct(v)} %`).join(', ');
            body.replaceChildren(el('p', { attr: { style: 'margin:12px 0 4px' }, text: `In use: ${held} of the time.` }),
                doubtChart(d, t => { note.textContent = t; }), note,
                fold('changes', 'Changes of clock', d.n_changes ? String(d.n_changes) : 'none',
                    say.length ? table(['When, UTC', 'From', 'To'], say) : el('p', { text: 'The same clock held all through.' })));
        }
        load();
        setInterval(() => { if (!document.hidden) load(); }, REFRESH_MS);
        return el('section', { cls: 'part' }, el('h2', { text: 'How far off could we be?' }),
            el('p', { cls: 'age', text: 'The receiver counts samples, and one pinned sample ties that count to UTC.  The line shows how far off the tie could be.  A dotted line marks where another clock stepped in.' }),
            el('div', { cls: 'seg', attr: { role: 'group', 'aria-label': 'Period', style: 'margin-top:16px' } }, ...buttons), body);
    }

    function timingPage(p, d, t) {
        const s = t.sentence, kids = [el('h1', { text: s.text })];
        kids.push(el('p', { cls: 'age', text: [s.detail, s.state === 'ok' ? `Reported ${ago(t.age_s)}.` : '',
            s.since ? `This clock took over on ${s.since.slice(0, 10)} at ${s.since.slice(11, 16)} UTC.` : '',
            t.doubt].filter(Boolean).join('  ') }));
        t.flags.forEach(f => kids.push(el('p', { cls: 'warn', text: `${f}.` })));
        const bars = t.clocks.filter(c => c.offset_ms !== null && c.sigma_ms);
        kids.push(el('h2', { text: 'Do the clocks agree?', attr: { style: 'margin-top:32px' } }),
            el('p', { cls: t.agreement.state === 'attention' ? 'warn' : '', attr: { style: 'margin-top:10px;font-size:20px' }, text: t.agreement.text }));
        if (bars.length > 1) {
            kids.push(el('p', { cls: 'note', attr: { style: 'margin-top:6px' },
                text: 'Each bar shows where one clock puts the time, against the one in use, and reaches twice its stated doubt each way.  Bars that don\'t touch disagree.' }), clockChart(bars));
        }
        if (t.clocks.length) {
            kids.push(table(['Clock', 'What it is', 'Offset', 'Doubt', 'Role', 'How we compare it'], t.clocks.map(c =>
                [c.tier, c.name, c.role === 'in use' ? '0' : span(c.offset_ms), span(c.sigma_ms), c.role, c.how])),
                el('p', { cls: 'note', attr: { style: 'margin-top:10px' }, text: 'A witness never sets the time.  It tells us when the clock in use goes wrong.' }),
                cli('smd timing'));
        }
        const below = [el('h2', { text: 'More', attr: { style: 'margin-top:32px' } })];
        const pc = t.computer;
        if (pc.verdict) {
            below.push(fold('computer', 'The computer\'s clock', pc.verdict === 'ok' ? 'fine' : pc.verdict,
                el('p', { text: `${String(pc.reason || '').replace(/^./, c => c.toUpperCase())}.  No recording depends on this clock: every sample gets its time from the receiver\'s own count.` }),
                table(['Compared with', 'Offset', 'Allowed'], pc.witnesses.map(w => [w.name,
                    w.unit === 'ms' ? span(w.value) : `${w.value} ${w.unit}`, w.unit === 'ms' ? span(w.bound) : `${w.bound} ${w.unit}`]))));
        }
        below.push(fold('radio', 'Time from radio alone', t.radio.stations.length ? `from ${t.radio.stations.join(', ')}` : 'nothing right now',
            el('p', { text: 'With no GPS at all, this station would take its time from the ticks of WWV, WWVH and BPM.  It works that out all day, uses it for nothing, and compares it with the clock in use.  The row for T3 above shows the result.' }),
            el('p', { attr: { style: 'margin-top:10px' }, text: 'The older page also draws a "calibrated" radio time.  That one is steered toward zero, so it says how steady the ticks are, and never whether they are right.' })),
            fold('budget', 'Budget', t.budget ? 'published' : 'not published yet',
                el('p', { text: 'Every correction, and what each adds to the doubt.  The timing program doesn\'t publish these yet, so this page shows none.' })),
            fold('older', 'The older page', 'until this page holds all it does', el('ul', { cls: 'fold-list' },
                ...p.links.map(([h, u]) => el('li', null, link(u, h))))));
        return [el('div', null, ...kids), el('div', null, ...below, ...working(p, d))];
    }

    // ── WWV/H ───────────────────────────────────────────────────────────
    // One hue, dark for weak and light for strong (checked for a dark page).
    const LEVELS = [[30, '#cce3fd', '30 dB and up'], [25, '#84b9f3', '25 to 30'], [20, '#338ced', '20 to 25'],
                    [15, '#2370cd', '15 to 20'], [-99, '#1757ac', 'under 15']];

    function dayChart(w) {
        const W = 800, L = 104, R = 4, ROW = 24, T = 4, H = T + w.rows.length * ROW + 24;
        const n = w.rows[0].cells.length, cw = (W - L - R) / n;
        const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'When each broadcast came through, and how strong, by half hour' });
        w.rows.forEach((r, i) => {
            const y = T + i * ROW;
            s.append(svg('text', { x: 0, y: y + 16, class: 'name' }, `${r.station} ${r.mhz}`));
            r.cells.forEach((c, j) => {
                const box = svg('rect', { x: L + j * cw + 1, y: y + 1, width: cw - 2, height: ROW - 2, rx: 2,
                    fill: c ? LEVELS.find(v => c[0] >= v[0])[1] : 'var(--panel)' });
                box.append(svg('title', {}, `${r.station} ${r.mhz} MHz, ${hhmm(w.start + j * w.cell_s)} UTC: ${
                    c ? `${c[0].toFixed(0)} dB, heard in ${c[1]} of 30 minutes` : 'not heard'}`));
                s.append(box);
            });
        });
        for (let j = 0; j < n; j++) {
            const t = w.start + j * w.cell_s;
            if (t % 10800 === 0 && j < n - 2) s.append(svg('text', { x: L + j * cw, y: H - 5 }, hhmm(t)));
        }
        const key = el('p', { cls: 'key' }, ...LEVELS.slice().reverse().map(([, c, t]) =>
            el('span', null, el('i', { attr: { style: `background:${c}` } }), t)),
            el('span', null, el('i', { attr: { style: 'background:var(--panel);outline:1px solid var(--rule)' } }), 'not heard'));
        return el('div', { cls: 'scroll' }, el('div', { cls: 'daychart' }, s), key);
    }

    let land = null;
    /** The world as seen from the station: distance and direction from the middle read true. */
    function mapChart(here, places) {
        const R = 180, D = Math.PI / 180, la0 = here.lat * D, lo0 = here.lon * D;
        const at = (lat, lon) => {
            const a = lat * D, o = lon * D - lo0;
            const c = Math.acos(Math.min(1, Math.max(-1, Math.sin(la0) * Math.sin(a) + Math.cos(la0) * Math.cos(a) * Math.cos(o))));
            const q = c < 1e-6 ? 1 : c / Math.sin(c);
            return [R * q * Math.cos(a) * Math.sin(o) / Math.PI,
                    -R * q * (Math.cos(la0) * Math.sin(a) - Math.sin(la0) * Math.cos(a) * Math.cos(o)) / Math.PI];
        };
        // Close enough that the farthest station sits near the edge.
        const reach = Math.max(...places.map(p => Math.hypot(...at(p.lat, p.lon)))), zoom = Math.max(1, 150 / reach);
        const s = svg('svg', { viewBox: '-190 -190 380 380', role: 'img', 'aria-label': 'Map centered on this station, with each time station' });
        const clip = svg('clipPath', { id: 'mapedge' });
        clip.append(svg('circle', { r: R }));
        const ring = r => r.reduce((p, v, i) => (i % 2 ? p : `${p}${i ? 'L' : 'M'}${at(r[i + 1], v).map(n => n.toFixed(1)).join(' ')}`), '') + 'Z';
        s.append(svg('circle', { r: R, fill: 'var(--sea)', stroke: 'var(--rule)' }),
                 clip, svg('g', { 'clip-path': 'url(#mapedge)' }));
        s.lastChild.append(svg('path', { d: (land || []).map(ring).join(''), fill: 'var(--land)', transform: `scale(${zoom})` }));
        s.append(
                 svg('circle', { r: 3, fill: 'var(--ink)' }));
        places.forEach(p => {
            const [x, y] = at(p.lat, p.lon).map(v => v * zoom), left = x < 0;
            const c = p.now ? 'var(--ok)' : 'var(--dim)';
            s.append(svg('line', { x1: 0, y1: 0, x2: x, y2: y, stroke: c, 'stroke-width': 1.5, 'stroke-dasharray': p.now ? 'none' : '3 4' }),
                     svg('circle', { cx: x, cy: y, r: 5, fill: c, stroke: 'var(--sea)', 'stroke-width': 2 }),
                     svg('text', { x: x + (left ? -9 : 9), y: y + 4, class: 'name', 'text-anchor': left ? 'end' : 'start' },
                         `${p.name}${p.now ? '' : ', quiet'}`));
        });
        return s;
    }

    /** A day of half hours as one line, with an optional band around it.
     *  Each point: [low, middle, high, what to say], or null for a gap. */
    function dayLine(w, points, opts) {
        const W = 420, H = 170, L = 40, R = 8, T = 10, B = 24;
        const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': opts.label });
        const seen = points.filter(Boolean);
        const lo = Math.min(opts.lo, ...seen.map(q => q[1])), hi = Math.max(opts.hi, ...seen.map(q => q[1]));
        const step = [1, 2, 5, 10, 20, 50, 100, 200, 500].find(v => (hi - lo) / v <= 5) || (hi - lo) / 4;
        const x = j => L + (j + 0.5) * (W - L - R) / points.length;
        const y = v => T + (hi - Math.min(hi, Math.max(lo, v))) / (hi - lo) * (H - T - B);
        for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
            s.append(svg('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: opts.signed && v === 0 ? 'var(--dim)' : 'var(--rule)' }),
                     svg('text', { x: L - 6, y: y(v) + 4, 'text-anchor': 'end' }, `${opts.signed && v > 0 ? '+' : ''}${v}`));
        }
        for (let j = 0; j < points.length; j++) {
            const t = w.start + j * w.cell_s;
            if (t % 21600 === 0 && j < points.length - 3) s.append(svg('text', { x: L + j * (W - L - R) / points.length, y: H - 5 }, hhmm(t)));
        }
        const runs = [];
        points.forEach((q, j) => {
            if (!q) return;
            if (j && points[j - 1]) runs[runs.length - 1].push([j, q]); else runs.push([[j, q]]);
        });
        const d = (run, k) => run.map(([j, q]) => `${x(j).toFixed(1)} ${y(q[k]).toFixed(1)}`);
        runs.forEach(run => {
            if (opts.band) s.append(svg('path', { d: `M${d(run, 2).concat(d(run, 0).reverse()).join('L')}Z`, fill: 'var(--blue)', 'fill-opacity': 0.25 }));
            if (run.length === 1) s.append(svg('circle', { cx: x(run[0][0]), cy: y(run[0][1][1]), r: 3, fill: 'var(--blue)' }));
            else s.append(svg('path', { d: `M${d(run, 1).join('L')}`, fill: 'none', stroke: 'var(--blue)', 'stroke-width': 2, 'stroke-linejoin': 'round' }));
        });
        points.forEach((q, j) => {
            if (!q) return;
            const hit = svg('rect', { x: L + j * (W - L - R) / points.length, y: T, width: (W - L - R) / points.length, height: H - T - B, fill: 'transparent' });
            hit.append(svg('title', {}, `${hhmm(w.start + j * w.cell_s)} UTC: ${q[3]}`));
            s.append(hit);
        });
        return s;
    }

    // The share of WWVB's minutes read, on the same hue as the strengths above.
    const SHARES = [[0.9, '#cce3fd', 'nearly all'], [0.6, '#84b9f3', 'most'], [0.3, '#338ced', 'some'], [0.001, '#1757ac', 'few']];

    function wwvbStrip(w, b) {
        const W = 800, L = 104, R = 4, ROW = 24, T = 4, H = T + ROW + 24;
        const n = b.cells.length, cw = (W - L - R) / n;
        const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'How many of its minutes we read from WWVB, by half hour' });
        s.append(svg('text', { x: 0, y: T + 16, class: 'name' }, 'WWVB 0.06'));
        b.cells.forEach((c, j) => {
            const share = c && c[1] ? c[0] / c[1] : 0;
            const box = svg('rect', { x: L + j * cw + 1, y: T + 1, width: cw - 2, height: ROW - 2, rx: 2,
                fill: share > 0 ? SHARES.find(v => share >= v[0])[1] : c ? 'var(--panel)' : 'none', stroke: c ? 'none' : 'var(--rule)', 'stroke-dasharray': '2 3' });
            box.append(svg('title', {}, `WWVB, ${hhmm(w.start + j * w.cell_s)} UTC: ${c ? `read ${c[0]} of ${c[1]} minutes` : 'no record'}`));
            s.append(box);
            const t = w.start + j * w.cell_s;
            if (t % 10800 === 0 && j < n - 2) s.append(svg('text', { x: L + j * cw, y: H - 5 }, hhmm(t)));
        });
        const key = el('p', { cls: 'key' }, ...SHARES.slice().reverse().map(([, c, t]) =>
            el('span', null, el('i', { attr: { style: `background:${c}` } }), t)),
            el('span', null, el('i', { attr: { style: 'background:var(--panel);outline:1px solid var(--rule)' } }), 'none'),
            b.cells.every(Boolean) ? null : el('span', null, el('i', { attr: { style: 'border:1px dashed var(--dim)' } }), 'no record'));
        return el('div', { cls: 'scroll' }, el('div', { cls: 'daychart' }, s), key);
    }

    function wwvbPart(w) {
        const b = w.wwvb;
        if (!b) return null;
        const reading = (name, value, note) => el('div', null, el('span', { text: name }), el('b', { text: value }), el('span', { text: note }));
        const ms = v => `${Math.abs(v).toFixed(1)} ms ${v < 0 ? 'early' : 'late'}`;
        const strong = b.cells.map(c => (c && c[2] !== null ? [c[2], c[2], c[2], `${c[2].toFixed(0)} dB`] : null));
        const came = (b.arrival || []).map(a => (a ? [a[0], a[1], a[2], `${ms(a[1])}, the middle of ${a[3]} minutes; half of them fell from ${ms(a[0])} to ${ms(a[2])}`] : null));
        const charts = [];
        if (strong.some(Boolean)) charts.push(el('div', null, el('h3', { text: `Strength, dB above the noise in ${b.snr_bandwidth_hz} Hz` }), dayLine(w, strong, { label: 'WWVB strength over the day', lo: 0, hi: 40 })));
        if (came.some(Boolean)) charts.push(el('div', null, el('h3', { text: 'Arrival, ms early or late' }), dayLine(w, came, { label: 'WWVB arrival time over the day', lo: -4, hi: 4, signed: true, band: true })));
        else charts.push(el('div', null, el('h3', { text: 'Arrival, ms early or late' }), el('p', { cls: 'dim', text: b.timed
            ? 'This station has just begun to record arrival times.  The chart needs a few minutes of them.'
            : 'This station doesn\'t record it yet.' })));
        return el('section', { attr: { id: 'wwvb', style: 'margin-top:40px' } },
            el('h2', { text: 'WWVB, on 60 kHz' }),
            el('p', { attr: { style: 'margin:8px 0 16px' }, cls: b.state === 'attention' ? 'warn' : '', text: b.text }),
            el('div', { cls: 'readings' },
                reading('Last minute read', b.named || 'none', b.age_s === null ? 'in 24 hours' : ago(b.age_s)),
                reading('This station\'s clock', b.agrees === null ? 'not checked' : b.agrees ? 'agrees' : 'disagrees', 'on which minute it is'),
                reading('Read in the last hour', `${b.hour[0]} of ${b.hour[1]}`, 'minutes'),
                reading('Strength', b.snr_db === null ? 'none' : `${b.snr_db.toFixed(0)} dB`, `above the noise in ${b.snr_bandwidth_hz} Hz`)),
            el('p', { cls: 'note', attr: { style: 'margin:20px 0 12px' }, text: 'WWVB sends a code each minute that names the minute.  One box for each half hour, UTC: the lighter the box, the more minutes we read.' }),
            wwvbStrip(w, b),
            charts.length ? el('div', { cls: 'charts' }, ...charts) : null,
            fold('wwvb-how', 'How to read these', '', el('p', { text: 'WWVB sends its ordinary code in 48 minutes of each hour.  From :10 to :15 and from :40 to :45 it sends a longer one, which we don\'t count.' }),
                came.some(Boolean) ? el('p', { attr: { style: 'margin-top:10px' }, text: 'Zero on the arrival chart marks the day\'s middle arrival, so the chart shows how the arrival moves, not how long the trip takes.  The band holds the middle half of the minutes.' }) : null,
                el('p', { attr: { style: 'margin-top:10px' }, text: `The strength compares the carrier with the noise in ${b.snr_bandwidth_hz} Hz, because the decoder averages 0.14 seconds of each second.  For the noise in 1 Hz (C/N0, in dB-Hz), add ${(10 * Math.log10(b.snr_bandwidth_hz)).toFixed(1)} dB.  The estimate stops at 40 dB.` })));
    }

    /** WWVB's phase above its strength, on one time scale, with the nights
     *  shaded.  A new count never joins the one before it. */
    function phaseChart(d, W, say) {
        const L = 46, R = 12, T = 8, P = 220, GAP = 34, Q = 90, H = T + P + GAP + Q + 26;
        const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'WWVB\'s phase and strength over the period' });
        const x = t => L + (t - d.start) / (d.end - d.start) * (W - L - R);
        d.dark.forEach(([a, b]) => [[T, P], [T + P + GAP, Q]].forEach(([top, h]) =>
            s.append(svg('rect', { x: x(a), y: top, width: Math.max(0, x(b) - x(a)), height: h, fill: 'var(--land)', 'fill-opacity': 0.3 }))));
        const panel = (k, top, h, least, signed) => {
            const seen = d.points.map(p => p[k]).filter(v => v !== null);
            let lo = Math.min(...seen), hi = Math.max(...seen);
            const pad = Math.max((least - (hi - lo)) / 2, (hi - lo) * 0.05);
            lo -= pad; hi += pad;
            const step = [0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find(v => (hi - lo) / v <= h / 36) || (hi - lo) / 4;
            const y = v => top + (hi - v) / (hi - lo) * h;
            for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
                s.append(svg('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: signed && v === 0 ? 'var(--dim)' : 'var(--rule)' }),
                         svg('text', { x: L - 6, y: y(v) + 4, 'text-anchor': 'end' }, `${signed && v > 0 ? '+' : ''}${v}`));
            }
            return y;
        };
        const yp = panel(1, T, P, 2, true);
        const some = d.points.some(p => p[2] !== null);
        const yq = some ? panel(2, T + P + GAP, Q, 6, false) : null;
        if (some) s.append(svg('text', { x: L, y: T + P + GAP - 10, class: 'name' }, 'Strength, dB'));
        const hours = (d.end - d.start) / 3600;
        const tick = (hours <= 6 ? 3600 : hours <= 24 ? 10800 : 86400) * (W < 500 ? 2 : 1);
        for (let t = Math.ceil(d.start / tick) * tick; t <= d.end; t += tick) {
            if (x(t) > W - 40) break;
            s.append(svg('text', { x: x(t), y: H - 6 }, tick < 80000 ? hhmm(t) : new Date(t * 1000).toISOString().slice(5, 10)));
        }
        let clear = '', weak = '', level = '', before = null;
        d.points.forEach((p, i) => {
            const on = before && before[4] === p[4], at = q => `${x(q[0]).toFixed(1)} ${yp(q[1]).toFixed(1)}`;
            if (before && !on) s.append(svg('line', { x1: x(p[0]), x2: x(p[0]), y1: T, y2: T + P, stroke: 'var(--dim)', 'stroke-dasharray': '2 4' }));
            const alone = !on && (!d.points[i + 1] || d.points[i + 1][4] !== p[4]);
            // A step to or from a weak reading is weak.
            const seg = on ? `M${at(before)}L${at(p)}` : alone ? `M${at(p)}h0.1` : '';
            if (p[3] || (on && before[3])) weak += seg; else clear += seg;
            if (some && p[2] !== null) {
                const near = before && before[2] !== null && p[0] - before[0] <= Math.max(120, 3 * hours * 3600 / 1000);
                level += `${near ? 'L' : 'M'}${x(p[0]).toFixed(1)} ${yq(p[2]).toFixed(1)}`;
            }
            before = p;
        });
        const line = (path, colour, more) => path && s.append(svg('path', { d: path, fill: 'none', stroke: colour, 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round', ...more }));
        line(weak, 'var(--warn)');
        line(clear, 'var(--blue)');
        line(level, 'var(--blue)');
        const hair = svg('line', { y1: T, y2: H - 26, stroke: 'var(--ink)', visibility: 'hidden' });
        s.append(hair);
        s.addEventListener('pointermove', ev => {
            const box = s.getBoundingClientRect();
            const t = d.start + ((ev.clientX - box.left) / box.width * W - L) / (W - L - R) * (d.end - d.start);
            const p = d.points.reduce((a, b) => (Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a));
            hair.setAttribute('x1', x(p[0])); hair.setAttribute('x2', x(p[0]));
            hair.setAttribute('visibility', 'visible');
            say(`${new Date(p[0] * 1000).toISOString().slice(5, 16).replace('T', ' ')} UTC: ${early(p[1])}${p[2] === null ? '' : `, ${p[2].toFixed(1)} dB`}${p[3] ? ', weak' : ''}`);
        });
        s.addEventListener('pointerleave', () => { hair.setAttribute('visibility', 'hidden'); say(''); });
        return s;
    }

    function early(us) { return Math.abs(us) < 0.05 ? 'no change' : `${Math.abs(us).toFixed(1)} µs ${us > 0 ? 'earlier' : 'later'}`; }

    /** Like periodPart, this keeps its place while the page redraws.  It
     *  stays out of sight where the station doesn't listen to WWVB, and says so
     *  where the station listens but its hf-timestd keeps no phase record. */
    function phasePart() {
        const body = el('div'), note = el('p', { cls: 'note readout' });
        let period = '24h';
        const buttons = [['6h', '6 hours'], ['24h', '24 hours'], ['7d', '7 days']].map(([k, t]) => {
            const b = el('button', { text: t, attr: { type: 'button', 'aria-pressed': String(k === period) } });
            b.addEventListener('click', () => {
                period = k;
                buttons.forEach(o => o.setAttribute('aria-pressed', String(o === b)));
                load();
            });
            return b;
        });
        const seg = el('div', { cls: 'seg', attr: { role: 'group', 'aria-label': 'Period', style: 'margin-top:16px' } }, ...buttons);
        const part = el('section', { cls: 'part', attr: { id: 'wwvb-phase' } }, el('h2', { text: 'Is WWVB\'s path changing?' }),
            el('p', { cls: 'age', text: 'WWVB\'s signal bounces off the lower edge of the ionosphere.  When that edge comes down, the trip gets shorter and the signal arrives earlier.  We see it in the phase of the 60 kHz carrier, to about a tenth of a microsecond.' }),
            seg, body);
        part.hidden = true;
        async function load() {
            const want = period;
            let d;
            try { d = await getJSON(`/api/pages/wwvb-phase/${want}`); } catch (e) { d = { kept: !part.hidden, points: [], reason: e.message }; }
            if (want !== period) return;
            part.hidden = !d.kept && !d.listens;
            seg.hidden = !d.kept;
            if (!d.kept) {
                body.replaceChildren(el('p', { cls: 'dim', text: 'This station doesn\'t record it yet.' }));
                return;
            }
            if (d.points.length < 2) {
                body.replaceChildren(el('p', { cls: 'dim', text: `No record of this period.  ${d.reason || ''}` }));
                return;
            }
            const box = style => el('i', { attr: { style } });
            const key = el('p', { cls: 'key' }, el('span', null, box('background:var(--blue);height:3px'), 'clear'),
                d.points.some(p => p[3]) ? el('span', null, box('background:var(--warn);height:3px'), 'weak: could be 8.3 µs off') : null,
                d.counts > 1 ? el('span', null, box('border-left:1px dashed var(--dim);border-radius:0;width:1px'), 'the count started over, from zero') : null,
                d.dark.length ? el('span', null, box('background:var(--land);opacity:.6'), 'night here or at Fort Collins; darker, both') : null);
            const every = { '6h': 1800, '24h': 3600, '7d': 21600 }[want], rows = [];
            d.points.forEach(p => {
                const slot = Math.floor(p[0] / every);
                if (rows.length && rows[rows.length - 1].slot === slot) return;
                rows.push({ slot, row: [new Date(p[0] * 1000).toISOString().slice(5, 16).replace('T', ' '), early(p[1]), p[2] === null ? '' : `${p[2].toFixed(1)} dB`, p[3] ? 'weak' : '', hhmm(p[4])] });
            });
            body.replaceChildren(...[el('p', { attr: { style: 'margin:12px 0 4px' }, text: d.text }),
                d.gps ? el('p', { cls: 'warn', text: d.gps }) : null,
                el('h3', { text: 'Arrival, µs earlier (+) or later', attr: { style: 'margin:14px 0 6px' } }),
                phaseChart(d, body.clientWidth || chartWidth(), t => { note.textContent = t; }), key, note,
                fold('phase-how', 'How to read this', '',
                    el('p', { text: 'We count the carrier\'s cycles, 60,000 each second.  The count says how the trip changes and never how long it takes, so each count starts from zero.' }),
                    el('p', { attr: { style: 'margin-top:10px' }, text: 'WWVB sends its code by turning the carrier over, half a cycle.  We take that out, and it leaves one doubt: in heavy noise a reading can land half a cycle off, 8.3 µs.' }),
                    el('p', { attr: { style: 'margin-top:10px' }, text: 'A count ends when the receiver restarts, when readings stop for more than a minute, or when noise hides it.  Nothing tells us how two counts line up.  The strength is measured against the receiver\'s full scale.' })),
                fold('phase-table', 'The numbers', `every ${every === 1800 ? 'half hour' : every === 3600 ? 'hour' : '6 hours'}`,
                    table(['When, UTC', 'Arrival', 'Strength', '', 'Count began'], rows.map(r => r.row).reverse()))].filter(Boolean));
        }
        load();
        setInterval(() => { if (!document.hidden) load(); }, REFRESH_MS);
        return part;
    }

    function wwvPage(p, d, w) {
        const kids = [el('h1', { text: w.sentence.text })];
        kids.push(el('p', { cls: 'age', text: [w.sentence.detail, w.age_s === null ? '' : `The recorder last listened ${ago(w.age_s)}.`]
            .filter(Boolean).join('  ') }));
        if (w.rows.length) {
            kids.push(el('h2', { text: 'The last 24 hours', attr: { style: 'margin-top:32px' } }),
                el('p', { cls: 'note', attr: { style: 'margin:6px 0 12px' }, text: 'One row for each broadcast, in MHz, and one box for each half hour, UTC.  The lighter the box, the stronger the signal: the station\'s tick, in dB above the noise in ' + w.snr_bandwidth_hz + ' Hz.' }),
                dayChart(w));
            const near = w.rows.filter(r => r.minutes >= 3 || r.last);
            const right = w.here ? el('div', null, el('h2', { text: 'Where' }), mapChart(w.here, w.places)) : null;
            kids.push(el('div', { cls: 'two', attr: { style: 'margin-top:32px' } },
                el('div', null, el('h2', { text: 'The last hour' }), table(['Broadcast', 'Heard', 'Strength', 'Path'], near.map(r =>
                    [`${r.station} ${r.mhz} MHz`, r.minutes ? `${r.minutes} minute${r.minutes === 1 ? '' : 's'}` : `last at ${hhmm(r.last)}`,
                     r.snr_db === null ? '' : `${r.snr_db.toFixed(0)} dB`, r.mode || '']))), right));
        }
        kids.push(wwvbPart(w));
        const below = [el('h2', { text: 'More', attr: { style: 'margin-top:32px' } }),
            fold('decide', 'What counts as heard', w.set_aside ? `${w.set_aside} minutes set aside` : 'nothing set aside',
                el('p', { text: `A minute counts when the station\'s tick arrives within ${w.on_time_ms} ms of the moment its path calls for.` }),
                w.set_aside ? el('p', { attr: { style: 'margin-top:10px' }, text: 'The rest carried a station\'s name and came at the wrong time.  Most often that is a strong WWV leaking into the filter for WWVH\'s tone.' }) : null,
                w.set_aside ? table(['Broadcast', 'Heard', 'Set aside'], w.rows.filter(r => r.other).map(r =>
                    [`${r.station} ${r.mhz} MHz`, `${r.day} minutes`, `${r.other} minutes`])) : null),
            fold('older', 'The older pages', 'until this page holds all they do', el('ul', { cls: 'fold-list' },
                ...p.links.map(([h, u]) => el('li', null, link(u, h)))))];
        return [el('div', null, ...kids), el('div', null, ...below, ...working(p, d))];
    }

    const OWN = { timing: timingPage, wwv: wwvPage };

    /** The parts of a client's page that redraw each minute, and between
     *  them the live rows, which keep their own time. */
    let livePart = null;
    function drawClient(p, d, own) {
        const [above, below] = own ? OWN[p.key](p, d, own) : clientPage(p, d);
        if (livePart) {
            if (livePart.parentNode) {
                livePart.previousSibling.replaceWith(above);
                livePart.nextSibling.replaceWith(below);
            } else {                    // the page showed an error in between
                $('main').replaceChildren(above, livePart, below);
            }
            return;
        }
        const names = p.watch.map(c => /^smd watch (wspr|psk|meteor|chirp|hfdl|mag)$/.exec(c)).filter(Boolean).map(m => m[1]);
        const rest = p.watch.filter(c => !names.some(n => c === `smd watch ${n}`));
        livePart = p.key === 'timing' ? periodPart() : p.key === 'wwv' ? phasePart() : own ? el('div') : el('div', null, p.watch.length ? el('h2', { text: 'Now', attr: { style: 'margin-top:32px' } }) : null,
            ...names.map(n => liveWatch(n, names.length > 1)), ...rest.map(cli));
        $('main').replaceChildren(above, livePart, below);
    }

    function clientPage(p, d) {
        const kids = [el('h1', { text: p.title }), el('p', { cls: 'age', text: p.question }),
            p.say.text === p.question ? null
                : el('p', { attr: { style: 'margin-top:20px;font-size:20px' }, text: p.say.text })];
        if (p.links.length) {
            kids.push(el('h2', { text: 'Charts', attr: { style: 'margin-top:32px' } }),
                el('ul', { cls: 'fold-list' }, ...p.links.map(([t, h]) => el('li', null, link(h, t)))));
        }
        return [el('div', null, ...kids), el('div', null, ...working(p, d))];
    }

    function working(p, d) {
        const below = [];
        below.push(el('h2', { text: 'Is it working?', attr: { style: 'margin-top:32px' } }),
            el('p', { cls: 'dim', text: checkAge(d).replace('lines', 'facts') }));
        const rows = p.clients.map(c => [c.name,
            c.checks.length ? c.checks.map(k => k.text).join('  ') : 'sigmond has no check for it yet',
            c.held === null ? 'no record' : bytes(c.held),
            c.version || 'unknown']);
        below.push(...pathPart(d.path));
        below.push(table(['Program', 'Last check', 'Holds', 'Version'], rows));
        return below;
    }

    async function drawScience() {
        let d;
        try {
            const [list, sun, own, ground, path] = await Promise.all([getJSON('/api/pages/science'),
                key ? null : getJSON('/api/pages/sun'), OWN[key] ? getJSON(`/api/pages/${key}`) : null,
                key === 'wwv' && !land ? getJSON('/static/land.json').catch(() => null) : land,
                PATH_KEYS.includes(key) ? getJSON(`/api/pages/path/${key}`).catch(() => null) : null]);
            land = ground;
            list.path = path;
            d = { list, sun, own };
        } catch (e) { failed($('main'), e); return false; }
        identity(d.list.identity);
        sidebar(d.list.groups);
        if (key) {
            const p = d.list.groups.flatMap(g => g.pages).find(q => q.key === key);
            if (p) document.title = `${p.title} - station-web`;
            if (p) drawClient(p, d.list, d.own);
            else $('main').replaceChildren(el('p', { text: 'This station doesn\'t run the program behind this page.' }));
        } else {
            $('main').replaceChildren(sunPart(d.sun), overview(d.list));
        }
        // The dashboard fetches NOAA's readings only when asked, so an old
        // first answer brings a new one a few seconds later.
        return d.list.stale || !!(d.sun && d.sun.readings.some(r => r.old));
    }

    // ── Contesting, in station-web's frame ──────────────────────────────
    async function drawFrame() {
        try {
            const f = await getJSON('/api/pages/frames');
            const url = new URL(f.contesting, location.href);
            if (!['http:', 'https:'].includes(url.protocol)) throw new Error('a bad address');
            $('where').replaceChildren(el('a', { text: 'Open in its own window',
                attr: { href: url.href, target: '_blank', rel: 'noopener' } }));
            $('main').replaceChildren(el('iframe', { attr: { src: url.href, title: 'Contesting dashboard',
                allow: 'autoplay; fullscreen; clipboard-write' } }));
            const s = await getJSON('/api/pages/science');
            if (s.identity && s.identity.callsign) $('callsign').textContent = s.identity.callsign;
        } catch (e) { if (!document.querySelector('iframe')) failed($('main'), e); }
    }

    const page = document.body.dataset.page;
    if (page === 'station_page') repeat(drawStation);
    if (page === 'setup') {
        // Someone may be moving an antenna: look every 15 s, for as long as
        // the page stays in front.
        const look = async () => {
            if (!document.hidden) await drawSetup();
            setTimeout(look, 15000);
        };
        look();
    }
    if (page === 'path') repeat(drawPath);
    if (page === 'science') repeat(drawScience);
    if (page === 'frame') drawFrame();
})();
