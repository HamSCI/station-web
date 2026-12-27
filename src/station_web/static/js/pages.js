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
            table(['Program', 'Holds', 'Days', 'Writes a day'], st.clients
                .filter(c => Number(c.held) > 0).sort((a, b) => b.held - a.held)
                .map(c => [c.client, bytes(c.held),
                           c.days_held === null ? 'unknown' : Number(c.days_held).toFixed(1),
                           bytes(c.rate_bytes_per_day)])),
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

    async function drawStation() {
        let d;
        try { d = await getJSON('/api/pages/station'); } catch (e) { failed($('answer'), e); return false; }
        identity(d.identity);
        if (wanted && (d.checked_at || 'none') !== wanted) wanted = null;
        const waiting = d.stale || !d.checked_at || !!wanted;
        const a = $('answer');
        a.dataset.checked = d.checked_at || 'none';
        a.replaceChildren(el('h1', { text: d.sentence.text }),
            el('p', { cls: 'age', text: [d.sentence.detail, d.stale ? '' : `Checked ${ago(d.age_s)}.`,
                waiting ? 'A new check is on its way, and takes about half a minute.' : '']
                .filter(Boolean).join('  ') }),
            el('div', { cls: 'acts' }, waiting ? null
                : el('button', { text: 'Check again', attr: { type: 'button' }, click: checkAgain })));
        $('problems').replaceChildren(...d.faults.map(p => problemCard(p, 'attention')),
                                      ...d.watch.map(p => problemCard(p, 'watch')));
        $('strips').replaceChildren(...d.lines.map(l => el('div', null,
            l.href ? el('b', null, link(l.href, l.name)) : el('b', { text: l.name }),
            el('span', { text: l.text + ' ' }), mark(l.state))));
        $('strips').querySelectorAll('a[href="#disk"]').forEach(n => n.addEventListener('click',
            () => { $('disk').open = true; }));
        $('folds').replaceChildren(checks(d.stages), programs(d.rows), disk(d.storage),
            fold('older', 'The older pages', 'until this page holds all they do',
                el('ul', { cls: 'fold-list' },
                    el('li', null, link('/static/home.html', 'Station, with viewers and versions')),
                    el('li', null, link('/check', 'Check, with configuration rules')),
                    el('li', null, link('/static/index.html', 'Status of the timing data')))));
        return waiting;
    }

    // ── Science ─────────────────────────────────────────────────────────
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
        const W = 640, H = 220, L = 34, R = 8, T = 10, B = 24;
        const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img',
                               'aria-label': 'X-rays from the Sun, by class' });
        const t0 = points[0][0], t1 = points[points.length - 1][0];
        const x = t => L + (t1 > t0 ? (t - t0) / (t1 - t0) : 0) * (W - L - R);
        const y = v => T + (1 - (Math.min(-3, Math.max(-8, Math.log10(Math.max(v, 1e-9)))) + 8) / 5) * (H - T - B);
        ['A', 'B', 'C', 'M', 'X'].forEach((c, i) => {
            const at = y(Math.pow(10, -8 + i));
            s.append(svg('line', { x1: L, x2: W - R, y1: at, y2: at, stroke: 'var(--rule)' }),
                     svg('text', { x: 4, y: at - 6 }, c));
        });
        for (let t = Math.ceil(t0 / 3600) * 3600; t <= t1; t += 3600) {
            if (x(t) < W - 30) s.append(svg('text', { x: x(t), y: H - 6 }, hhmm(t)));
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
        const W = 640, H = 220, L = 34, R = 8, T = 10, B = 24;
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
            if (w > 60 || i % 2 === 0) s.append(svg('text', { x, y: H - 6 }, hhmm(t)));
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
        if (charts.length) box.append(el('div', { cls: 'two', attr: { style: 'margin-top:24px' } }, ...charts));
        if (sun.source) box.append(el('p', { cls: 'note', text: `Source: ${sun.source}.` }));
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

    function clientPage(p, d) {
        const kids = [el('h1', { text: p.title }), el('p', { cls: 'age', text: p.question }),
            el('p', { attr: { style: 'margin-top:20px;font-size:20px' }, text: p.say.text })];
        if (p.links.length) {
            kids.push(el('h2', { text: 'Charts', attr: { style: 'margin-top:32px' } }),
                el('ul', { cls: 'fold-list' }, ...p.links.map(([t, h]) => el('li', null, link(h, t)))));
        }
        if (p.watch.length) {
            kids.push(el('h2', { text: 'Now', attr: { style: 'margin-top:32px' } }),
                el('p', { cls: 'dim', text: 'This page will show the live rows here.  Until then, a terminal does.' }),
                ...p.watch.map(cli));
        }
        kids.push(el('h2', { text: 'Is it working?', attr: { style: 'margin-top:32px' } }),
            el('p', { cls: 'dim', text: checkAge(d).replace('lines', 'facts') }));
        const rows = p.clients.map(c => [c.name,
            c.checks.length ? c.checks.map(k => k.text).join('  ') : 'sigmond has no check for it yet',
            c.days_held === null ? 'no record' : `${Number(c.days_held).toFixed(1)} days, ${bytes(c.held)}`,
            c.version || 'unknown']);
        kids.push(table(['Program', 'Last check', 'Holds', 'Version'], rows));
        return el('div', null, ...kids);
    }

    async function drawScience() {
        let d;
        try {
            const [list, sun] = await Promise.all([getJSON('/api/pages/science'),
                key ? null : getJSON('/api/pages/sun')]);
            d = { list, sun };
        } catch (e) { failed($('main'), e); return false; }
        identity(d.list.identity);
        sidebar(d.list.groups);
        if (key) {
            const p = d.list.groups.flatMap(g => g.pages).find(q => q.key === key);
            if (p) document.title = `${p.title} - station-web`;
            $('main').replaceChildren(p ? clientPage(p, d.list)
                : el('p', { text: 'This station doesn\'t run the program behind this page.' }));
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
    if (page === 'science') repeat(drawScience);
    if (page === 'frame') drawFrame();
})();
