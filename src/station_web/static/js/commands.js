/**
 * The Commands page ("/commands"): every command the station's programs
 * offer, as a tree that starts closed: program, command, subcommand, and
 * inside each its arguments and the example people wrote.  The search box
 * narrows the tree in place and lists the documentation headings that match.
 *
 * Every server string reaches the page as text content.  The one exception
 * is an example's markdown, which the same renderer docs.html uses (marked)
 * turns into markup; examples come from the docs roots, at the docs
 * browser's own trust level.  Without marked, an example shows as plain text.
 */
const CommandsPage = (() => {
    const MAX_HITS = 50;
    // Above this many matches the tree keeps the programs closed and shows counts.
    const MAX_UNFOLD = 60;
    // Every command drawn: {node, own, parent, program, path, hay}.
    let entries = [];
    let programs = [];
    let before = null;   // what stood open before the search began

    function el(tag, props = {}, kids = []) {
        const n = document.createElement(tag);
        if (props.cls) n.className = props.cls;
        if (props.text !== undefined) n.textContent = String(props.text);
        for (const [k, v] of Object.entries(props.attrs || {})) n.setAttribute(k, v);
        for (const k of kids) n.appendChild(k);
        return n;
    }

    /** "5 s", "12 min", "3 h", "2 d": how long ago, from seconds. */
    function ageText(seconds) {
        if (seconds === null || seconds === undefined || !isFinite(seconds)) return 'unknown';
        const s = Math.max(0, Math.round(seconds));
        if (s < 90) return `${s} s`;
        if (s < 5400) return `${Math.round(s / 60)} min`;
        if (s < 129600) return `${Math.round(s / 3600)} h`;
        return `${Math.round(s / 86400)} d`;
    }

    /** The fragment a command's section carries: its path, spaces as "-". */
    function anchorId(path) {
        return String(path).replace(/\s+/g, '-');
    }

    /** Index entries whose text, context or flags hold ``query`` (case-insensitive). */
    function filter(index, query) {
        const q = String(query || '').trim().toLowerCase();
        if (!q) return [];
        return (index || []).filter(e =>
            String(e.text || '').toLowerCase().includes(q) ||
            String(e.context || '').toLowerCase().includes(q) ||
            String(e.flags || '').toLowerCase().includes(q));
    }

    /** The documentation headings that match, folded into one row. */
    function renderHits(box, index, query, unfold) {
        const hits = filter(index, query).filter(h => h.kind !== 'command');
        if (!hits.length) { box.replaceChildren(); return; }
        const list = el('ul', { cls: 'cmd-hits' });
        for (const h of hits.slice(0, MAX_HITS)) {
            list.appendChild(el('li', { cls: 'cmd-hit' }, [
                el('a', { text: h.text, attrs: { href: h.href } }),
                el('span', { cls: 'sp-note', text: h.context ? ` - ${h.context}` : '' })]));
        }
        const kids = [el('summary', { text: `Documentation headings that match (${hits.length})` }), list];
        if (hits.length > MAX_HITS) {
            kids.push(el('div', { cls: 'sp-note', text: `${hits.length - MAX_HITS} more; narrow the search.` }));
        }
        const d = el('details', { cls: 'cmd-docs' }, kids);
        d.open = !!unfold;
        box.replaceChildren(d);
    }

    /**
     * Narrow the tree to the commands that hold every word of ``query`` in
     * their path, help or arguments, with their parents open around them.
     * An empty query puts the tree back as it stood.  Returns the count.
     */
    function applyFilter(query) {
        const words = String(query || '').toLowerCase().split(/\s+/).filter(Boolean);
        const nodes = programs.map(p => p.node).concat(entries.filter(e => !e.root).map(e => e.node));
        if (!words.length) {
            nodes.forEach((n, i) => {
                n.hidden = false;
                if (before) n.open = before[i];
            });
            for (const e of entries) e.own.hidden = false;
            for (const p of programs) p.count.textContent = p.countText;
            before = null;
            return entries.length;
        }
        if (!before) before = nodes.map(n => !!n.open);
        const hits = entries.filter(e => words.every(w => e.hay.includes(w)));
        const unfold = hits.length <= MAX_UNFOLD;
        const matched = new Set(hits);
        const around = new Set();
        for (const h of hits) for (let e = h.parent; e; e = e.parent) around.add(e);
        for (const e of entries) {
            // A parent shown only for its children keeps its own details out of the way.
            e.own.hidden = !matched.has(e);
            if (e.root) continue;
            e.node.hidden = !(matched.has(e) || around.has(e));
            e.node.open = unfold && around.has(e);
        }
        for (const p of programs) {
            const n = hits.filter(h => h.program === p).length;
            p.node.hidden = n === 0;
            p.node.open = unfold && n > 0;
            p.count.textContent = `${n} of ${p.countText}`;
        }
        return hits.length;
    }

    function closeAll() {
        for (const p of programs) p.node.open = false;
        for (const e of entries) if (!e.root) e.node.open = false;
    }

    /** Open the section a link names, and every section around it. */
    function openTo(id) {
        const e = entries.find(x => anchorId(x.path) === id);
        if (e) {
            for (let x = e; x; x = x.parent) x.node.open = true;
            e.program.node.open = true;
            return e.node;
        }
        const p = programs.find(x => `program-${anchorId(x.name)}` === id);
        if (p) { p.node.open = true; return p.node; }
        return null;
    }

    function renderFreshness(box, f, programCount) {
        let msg;
        if (!f || !f.available) {
            msg = `No command reference yet: ${(f && f.error) || 'snapshot unavailable'}.`;
        } else if (f.error) {
            msg = `The command reference holds nothing usable: ${f.error}.`;
        } else if (programCount === 0) {
            msg = 'No program is recorded yet. Run `smd admin cli-reference build` ' +
                  'on the station to record them.';
        } else {
            msg = `Reference built ${ageText(f.age_s)} ago` +
                  (f.stale ? ' (stale: the snapshot timer has not refreshed it)' : '') + '.';
        }
        box.replaceChildren(el('span', { cls: 'sp-note', text: msg }));
    }

    function argRow(a) {
        const names = (a.flags && a.flags.length) ? a.flags.join(', ') : (a.name || '');
        const extra = [];
        if (a.required) extra.push('required');
        if (a.choices && a.choices.length) extra.push(`choices: ${a.choices.join(', ')}`);
        // A flag takes no value: "default: False; nargs: 0" says nothing more.
        const flag = String(a.nargs) === '0';
        if (a.default !== null && a.default !== undefined && !(flag && String(a.default) === 'False')) extra.push(`default: ${a.default}`);
        if (a.nargs && !flag) extra.push(`nargs: ${a.nargs}`);
        return el('tr', {}, [
            el('td', { cls: 'cmd-arg-name', text: names + (a.metavar ? ` ${a.metavar}` : '') }),
            el('td', { text: a.kind || '' }),
            el('td', { text: a.help || '' }),
            el('td', { text: extra.join('; ') })]);
    }

    function argTable(args) {
        const head = el('tr', {}, ['Argument', 'Kind', 'Help', 'Notes'].map(t => el('th', { text: t })));
        return el('table', { cls: 'sp-table cmd-args' }, [
            el('thead', {}, [head]), el('tbody', {}, args.map(argRow))]);
    }

    function exampleBlock(md, markdown) {
        const box = el('div', { cls: 'cmd-example' });
        if (typeof markdown === 'function') {
            box.innerHTML = markdown(md);
        } else {
            box.appendChild(el('pre', { text: md }));
        }
        return box;
    }

    /** What a command itself accepts: its path, description, arguments, example. */
    function ownDetails(c, markdown, shown) {
        const kids = [el('div', { cls: 'cmd-path' }, [
            el('a', { text: c.path, attrs: { href: `#${anchorId(c.path)}`, title: 'Link to this command' } })])];
        if (c.description && c.description.trim() !== shown) {
            kids.push(el('div', { cls: 'cmd-desc', text: c.description }));
        }
        if (c.arguments && c.arguments.length) kids.push(argTable(c.arguments));
        if (c.example) kids.push(exampleBlock(c.example, markdown));
        return el('div', { cls: 'cmd-own' }, kids);
    }

    function haystack(c) {
        const args = (c.arguments || []).map(a =>
            [a.name, ...(a.flags || []), a.help].filter(Boolean).join(' '));
        return [c.path, c.help, c.description, ...args].filter(Boolean).join(' ').toLowerCase();
    }

    function plural(n, word) { return `${n} ${word}${n === 1 ? '' : 's'}`; }

    /**
     * One program, closed: its commands nest by path, so "smd admin sdr list"
     * sits inside "sdr", inside "admin".  A command whose parent the walk did
     * not record hangs from the nearest one it did.
     */
    function programCard(p, markdown) {
        const name = String(p.program);
        const root = p.commands.find(c => c.path === name);
        const countText = plural(p.commands.filter(c => c !== root).length, 'command');
        const count = el('span', { cls: 'cmd-count', text: countText });
        // Argparse gives a program's one line as its description, seldom as help.
        const line = root ? (root.help || root.description || '').trim() : '';
        const about = line === name || line.includes('\n') ? '' : line;
        const head = [el('span', { cls: 'cmd-name', text: name }),
                      el('span', { cls: 'cmd-help', text: about })];
        if (p.stale) head.push(el('span', { cls: 'badge st-warn cmd-stale', text: 'stale' }));
        head.push(count);
        const body = el('div', { cls: 'cmd-body' });
        const node = el('details', { cls: 'card cmd-program', attrs: { id: `program-${anchorId(name)}` } },
                        [el('summary', {}, head), body]);
        const program = { name, node, count, countText };
        programs.push(program);

        const from = [p.component && p.component !== name ? `part of ${p.component}` : '',
                      p.version ? `version ${p.version}` : ''].filter(Boolean).join(', ');
        if (from) body.appendChild(el('div', { cls: 'sp-note', text: from }));
        if (p.aliases && p.aliases.length) {
            body.appendChild(el('div', { cls: 'sp-note cmd-aliases', text: `also: ${p.aliases.join(', ')}` }));
        }
        if (p.error || !p.commands.length) {
            count.textContent = program.countText = 'unavailable';
            body.appendChild(el('div', { cls: 'sp-note cmd-unavailable',
                text: `Reference unavailable: ${p.error || 'the walk found no commands.'}` }));
        }

        const byPath = new Map();
        const add = (c, isRoot) => {
            let parent = null;
            if (!isRoot) {
                const words = c.path.split(/\s+/);
                for (let n = words.length - 1; n > 0 && !parent; n--) {
                    parent = byPath.get(words.slice(0, n).join(' ')) || null;
                }
            }
            const own = ownDetails(c, markdown, isRoot ? (line.includes('\n') ? '' : line) : (c.help || c.description || '').trim());
            const entry = { path: c.path, own, parent, program, root: isRoot, hay: haystack(c) };
            if (isRoot) {
                own.setAttribute('id', anchorId(c.path));
                entry.node = node;
                entry.body = body;
                body.appendChild(own);
            } else {
                const above = parent ? parent.path : name;
                const short = c.path.startsWith(`${above} `) ? c.path.slice(above.length + 1) : c.path;
                entry.body = el('div', { cls: 'cmd-body' }, [own]);
                entry.node = el('details', { cls: 'cmd', attrs: { id: anchorId(c.path) } }, [
                    el('summary', {}, [el('span', { cls: 'cmd-name', text: short }),
                                       el('span', { cls: 'cmd-help', text: c.help || c.description || '' })]),
                    entry.body]);
                (parent ? parent.body : body).appendChild(entry.node);
            }
            byPath.set(c.path, entry);
            entries.push(entry);
        };
        if (root) add(root, true);
        // Shorter paths first, so a parent always stands before its children.
        p.commands.filter(c => c !== root)
            .map((c, i) => ({ c, i, n: c.path.split(/\s+/).length }))
            .sort((a, b) => a.n - b.n || a.i - b.i)
            .forEach(x => add(x.c, false));
        return node;
    }

    function listCard(title, items) {
        return el('details', { cls: 'cmd-closing' }, [
            el('summary', { text: `${title} (${items.length})` }),
            items.length ? el('ul', {}, items.map(t => el('li', { text: t })))
                         : el('div', { cls: 'sp-note', text: 'None.' })]);
    }

    /** Draw the reference into ``box``; ``opts.markdown`` renders an example. */
    function renderReference(box, ref, opts = {}) {
        const markdown = opts.markdown || null;
        entries = []; programs = []; before = null;
        const kids = (ref.programs || []).map(p => programCard(p, markdown));
        if ((ref.programs || []).length) {
            kids.push(listCard('Commands without an example', ref.missing_examples || []));
            kids.push(listCard('Example sections that match no command',
                (ref.unmatched_examples || []).map(u => `${u.program}: ${u.heading}`)));
        }
        box.replaceChildren(...kids);
    }

    async function getJSON(url) {
        const r = await fetch(url);
        if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
        return r.json();
    }

    async function init() {
        const err = document.getElementById('error-container');
        const fail = m => { err.textContent = m; err.style.display = m ? 'block' : 'none'; };
        let index = [];
        try {
            const [ref, idx] = await Promise.all([
                getJSON('/commands/reference'), getJSON('/commands/search-index')]);
            index = idx;
            renderFreshness(document.getElementById('cmd-fresh'), ref.freshness,
                            (ref.programs || []).length);
            renderReference(document.getElementById('cmd-programs'), ref, {
                markdown: (typeof marked !== 'undefined') ? (md => marked.parse(md)) : null });
            followHash();
        } catch (e) {
            fail(`Could not load the command reference: ${e.message}`);
        }
        window.addEventListener('hashchange', followHash);
        const input = document.getElementById('cmd-search');
        const results = document.getElementById('cmd-results');
        const status = document.getElementById('cmd-status');
        input.addEventListener('input', () => {
            const q = input.value.trim();
            const n = applyFilter(q);
            status.textContent = !q ? '' : n === 0 ? 'No command matches.'
                : `${plural(n, 'command')} ${n === 1 ? 'matches' : 'match'}` +
                  (n > MAX_UNFOLD ? '; open a program, or add a word to narrow it.' : '.');
            renderHits(results, index, q, q && n === 0);
        });
        document.getElementById('cmd-close').addEventListener('click', closeAll);
    }

    function followHash() {
        let want = (window.location.hash || '').slice(1);
        try { want = decodeURIComponent(want); } catch (e) { /* a stray %: use it as written */ }
        const target = want && openTo(want);
        if (!target) return;
        // A search may have hidden the target: clear it, then open again.
        if (before) {
            document.getElementById('cmd-search').value = '';
            document.getElementById('cmd-status').textContent = '';
            document.getElementById('cmd-results').replaceChildren();
            applyFilter('');
            openTo(want);
        }
        if (target.scrollIntoView) target.scrollIntoView();
    }

    if (typeof document !== 'undefined' && document.body && document.body.getAttribute &&
        document.body.getAttribute('data-page') === 'commands') {
        if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
        else init();
    }

    return { filter, applyFilter, openTo, closeAll, renderHits, renderFreshness, renderReference, anchorId, ageText };
})();
if (typeof window !== 'undefined') window.CommandsPage = CommandsPage;
