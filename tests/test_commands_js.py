"""commands.js behaviour in node: the page drawn from a reference answer.

The fake DOM throws on ``innerHTML``, so server data that reached markup
fails the test; examples render through an injected markdown function.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = (Path(__file__).resolve().parents[1] / "src" / "station_web" / "static" / "js"
      / "commands.js")

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")

PRELUDE = r"""
function mk(tag) {
  const n = { tag, children: [], textContent: '', className: '', attrs: {},
    appendChild(k) { this.children.push(k); return k; },
    replaceChildren(...k) { this.children = k; this.textContent = ''; },
    setAttribute(a, v) { this.attrs[a] = String(v); }, addEventListener() {} };
  Object.defineProperty(n, 'innerHTML', { set(v) { this.html = v; }, get() { return this.html; } });
  return n;
}
globalThis.window = globalThis;
globalThis.document = { createElement: mk,
  createTextNode: t => ({ tag: '#text', textContent: String(t), children: [], className: '', attrs: {} }) };
function text(n) { return (n.textContent || '') + (n.children || []).map(text).join(''); }
function all(n, pred) { const out = []; (function w(x) { if (pred(x)) out.push(x); (x.children || []).forEach(w); })(n); return out; }
function byClass(n, c) { return all(n, x => (x.className || '').split(' ').includes(c)); }
const box = mk('div');
"""


def _run(body, expr):
    script = PRELUDE + JS.read_text() + "\n" + body + f"\nconsole.log(JSON.stringify({expr}));\n"
    r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def _cmd(path, **over):
    c = {"path": path, "help": "h", "description": "", "arguments": [], "example": None}
    c.update(over)
    return c


def _prog(name, commands, **over):
    p = {"program": name, "component": "sigmond", "version": "1", "stale": False,
         "error": None, "commands": commands}
    p.update(over)
    return p


def _ref(programs, **over):
    r = {"freshness": {"available": True, "stale": False, "age_s": 30, "error": None},
         "programs": programs, "missing_examples": [], "unmatched_examples": []}
    r.update(over)
    return r


def _render(ref, expr, opts="{}"):
    return _run(f"CommandsPage.renderReference(box, {json.dumps(ref)}, {opts});", expr)


def test_failed_walk_shows_reference_unavailable_with_the_error():
    ref = _ref([_prog("bad", [], error="entry point failed to import")])
    out = _render(ref, "byClass(box, 'cmd-unavailable').map(text)")
    assert out == ["Reference unavailable: entry point failed to import"]


def test_stale_badge_only_where_stale():
    ref = _ref([_prog("a", [_cmd("a go")], stale=True), _prog("b", [_cmd("b go")])])
    out = _render(ref, "byClass(box, 'cmd-stale').map(text)")
    assert out == ["stale"]


def test_closing_sections_list_missing_and_unmatched():
    ref = _ref([_prog("smd", [_cmd("smd check")])], missing_examples=["smd check"],
               unmatched_examples=[{"program": "smd", "heading": "smd chek"}])
    out = _render(ref, "byClass(box, 'cmd-closing').map(text)")
    assert "Commands without an example" in out[0] and "smd check" in out[0]
    assert "Example sections that match no command" in out[1] and "smd: smd chek" in out[1]


def test_command_anchor_and_arguments_table():
    arg = {"name": "x", "flags": ["--x"], "kind": "option", "help": "an x", "choices": ["a", "b"],
           "default": "a", "required": True, "nargs": None, "metavar": "X"}
    ref = _ref([_prog("smd", [_cmd("smd admin docs", arguments=[arg])])])
    out = _render(ref, "[all(box, n => n.attrs && n.attrs.id === 'smd-admin-docs').length,"
                       " byClass(box, 'cmd-arg-name').map(text), all(box, n => n.tag === 'tr').map(text)]")
    assert out[0] == 1 and out[1] == ["--x X"]
    assert "choices: a, b" in out[2][1] and "required" in out[2][1]


def test_example_goes_through_the_markdown_renderer():
    ref = _ref([_prog("smd", [_cmd("smd check", example="*hi*")])])
    out = _render(ref, "byClass(box, 'cmd-example').map(n => n.html)",
                  "{markdown: md => '<em>' + md + '</em>'}")
    assert out == ["<em>*hi*</em>"]


def test_example_without_renderer_is_plain_text():
    ref = _ref([_prog("smd", [_cmd("smd check", example="<b>x</b>")])])
    assert _render(ref, "byClass(box, 'cmd-example').map(text)") == ["<b>x</b>"]


def test_server_strings_never_reach_innerhtml():
    ref = _ref([_prog("<img>", [_cmd("<img> go", help="<script>")], error=None)])
    out = _render(ref, "text(box)")
    assert "<script>" in out


def test_filter_is_case_insensitive_over_text_and_context():
    idx = [{"kind": "command", "text": "smd Check", "context": "run", "href": "/a"},
           {"kind": "heading", "text": "Other", "context": "sigmond/CHECK.md", "href": "/b"},
           {"kind": "heading", "text": "nope", "context": "x", "href": "/c"}]
    out = _run(f"var i = {json.dumps(idx)};", "[CommandsPage.filter(i, 'check').map(e => e.href),"
                                              " CommandsPage.filter(i, '  ').length]")
    assert out == [["/a", "/b"], 0]


def test_freshness_says_why_when_unavailable():
    out = _run("CommandsPage.renderFreshness(box, {available: false, error: 'snapshot not written yet'});",
               "text(box)")
    assert "snapshot not written yet" in out


def test_filter_matches_a_commands_flags():
    idx = [{"kind": "command", "text": "smd check", "context": "run", "flags": "--json --quiet",
            "href": "/a"},
           {"kind": "command", "text": "smd list", "context": "list", "flags": "", "href": "/b"}]
    out = _run(f"var i = {json.dumps(idx)};",
               "[CommandsPage.filter(i, '--quiet').map(e => e.href), CommandsPage.filter(i, '--nope').length]")
    assert out == [["/a"], 0]


def test_empty_reference_says_no_program_is_recorded_and_names_the_build():
    out = _run("CommandsPage.renderFreshness(box, {available: true, stale: false, age_s: 30, error: null}, 0);",
               "text(box)")
    assert "No program is recorded yet" in out
    assert "smd admin cli-reference build" in out
    assert "Reference built" not in out


def test_nonempty_reference_still_says_how_old_it_is():
    out = _run("CommandsPage.renderFreshness(box, {available: true, stale: false, age_s: 30, error: null}, 3);",
               "text(box)")
    assert "Reference built 30 s ago" in out


def test_aliases_show_under_the_program_title():
    ref = _ref([_prog("hf-timestd", [_cmd("hf-timestd status")], aliases=["timestd", "ts"]),
                _prog("alpha", [_cmd("alpha go")], aliases=[])])
    out = _render(ref, "byClass(box, 'cmd-aliases').map(text)")
    assert out == ["also: timestd, ts"]


TREE = _ref([
    _prog("smd", [_cmd("smd", help="the manager", description="long text"),
                  _cmd("smd admin", help="maintenance"),
                  _cmd("smd admin sdr", help="cards"),
                  _cmd("smd admin sdr list", help="show each card",
                       arguments=[{"name": "json", "flags": ["--json"], "kind": "option",
                                   "help": "machine form", "choices": None, "default": None,
                                   "required": False, "nargs": None, "metavar": None}]),
                  _cmd("smd check", help="does this station work")]),
    _prog("hf-tec", [_cmd("hf-tec", help="hf-tec"), _cmd("hf-tec run now", help="go")])])

VIEW = """
const shown = () => all(box, n => n.tag === 'details' && n.attrs.id && !n.hidden).map(n => n.attrs.id);
const open = () => all(box, n => n.tag === 'details' && n.attrs.id && n.open).map(n => n.attrs.id);
"""


def _tree(body, expr):
    return _run(f"CommandsPage.renderReference(box, {json.dumps(TREE)}, {{}});" + VIEW + body, expr)


def test_the_page_opens_as_a_closed_list_of_programs():
    out = _tree("", "[box.children.filter(n => n.attrs.id).map(n => [n.tag, n.attrs.id]), open(),"
                    " byClass(box, 'cmd-count').map(text), byClass(box, 'cmd-closing').map(n => [n.tag, !!n.open])]")
    assert out[0] == [["details", "program-smd"], ["details", "program-hf-tec"]]
    assert out[1] == []
    assert out[2] == ["4 commands", "1 command"]
    assert out[3] == [["details", False]] * 2


def test_subcommands_nest_inside_their_parent_under_a_short_name():
    out = _tree("const at = id => all(box, n => n.attrs.id === id)[0];",
                "[all(at('smd-admin-sdr'), n => n.attrs.id === 'smd-admin-sdr-list').length,"
                " all(at('smd-check'), n => n.attrs.id === 'smd-admin').length,"
                " byClass(at('smd-admin-sdr-list'), 'cmd-name').map(text),"
                " byClass(at('smd-admin-sdr-list'), 'cmd-path').map(text),"
                " byClass(at('hf-tec-run-now'), 'cmd-name').map(text)]")
    assert out == [1, 0, ["list"], ["smd admin sdr list"], ["run now"]]


def test_a_child_recorded_before_its_parent_still_nests():
    ref = _ref([_prog("a", [_cmd("a b c"), _cmd("a b"), _cmd("a")])])
    out = _render(ref, "all(all(box, n => n.attrs.id === 'a-b')[0], n => n.attrs.id === 'a-b-c').length")
    assert out == 1


def test_a_link_opens_its_command_and_everything_around_it():
    out = _tree("const hit = CommandsPage.openTo('smd-admin-sdr-list');",
                "[hit.attrs.id, open(), CommandsPage.openTo('nope')]")
    assert out == ["smd-admin-sdr-list",
                   ["program-smd", "smd-admin", "smd-admin-sdr", "smd-admin-sdr-list"], None]


def test_a_link_to_a_program_or_its_root_command_opens_the_program():
    for name in ("smd", "program-smd"):
        assert _tree(f"CommandsPage.openTo('{name}');", "open()") == ["program-smd"]


def test_search_leaves_matches_and_their_parents():
    out = _tree("const n = CommandsPage.applyFilter('SDR --json');", "[n, shown(), open()]")
    assert out == [1, ["program-smd", "smd-admin", "smd-admin-sdr", "smd-admin-sdr-list"],
                   ["program-smd", "smd-admin", "smd-admin-sdr"]]


def test_search_hides_the_details_of_a_parent_that_did_not_match():
    out = _tree("CommandsPage.applyFilter('card');",
                "byClass(box, 'cmd-own').filter(n => !n.hidden).map(n => text(byClass(n, 'cmd-path')[0]))")
    assert out == ["smd admin sdr", "smd admin sdr list"]


def test_clearing_the_search_puts_the_tree_back():
    out = _tree("CommandsPage.openTo('smd-check'); CommandsPage.applyFilter('car');"
                " CommandsPage.applyFilter('card'); CommandsPage.applyFilter('');",
                "[open(), shown().length, byClass(box, 'cmd-own').some(n => n.hidden),"
                " byClass(box, 'cmd-count').map(text)]")
    assert out == [["program-smd", "smd-check"], 7, False, ["4 commands", "1 command"]]


def test_a_search_that_matches_too_much_keeps_programs_closed():
    ref = _ref([_prog("p", [_cmd(f"p c{i}") for i in range(61)])])
    out = _render(ref, "[CommandsPage.applyFilter('p'), all(box, n => n.open).length,"
                       " CommandsPage.applyFilter('c60'), all(box, n => n.open).length]")
    assert out == [61, 0, 1, 1]


def test_close_all_closes_everything():
    assert _tree("CommandsPage.openTo('smd-admin-sdr-list'); CommandsPage.closeAll();", "open()") == []


def test_heading_hits_fold_into_one_row_and_leave_commands_to_the_tree():
    idx = [{"kind": "command", "text": "smd check", "context": "", "flags": "", "href": "/a"},
           {"kind": "heading", "text": "How to check", "context": "sigmond/x.md", "href": "/b"}]
    out = _run(f"var i = {json.dumps(idx)}; CommandsPage.renderHits(box, i, 'check');",
               "[box.children[0].tag, box.children[0].open, all(box, n => n.tag === 'a').map(n => n.attrs.href)]")
    assert out == ["details", False, ["/b"]]


def test_a_programs_row_says_what_it_does_once():
    ref = _ref([_prog("p", [_cmd("p", help="", description="records things"), _cmd("p go")]),
                _prog("q", [_cmd("q", help="", description="first line\nsecond"), _cmd("q go")]),
                _prog("r", [_cmd("r", help="", description="r")])])
    out = _render(ref, "box.children.filter(n => n.attrs.id).map(n =>"
                       " [text(byClass(n, 'cmd-help')[0]), byClass(n, 'cmd-desc').map(text)])")
    assert out == [["records things", []], ["", ["first line\nsecond"]], ["", []]]


def test_a_plain_flag_carries_no_default_and_no_count():
    flag = {"name": "x", "flags": ["--x"], "kind": "flag", "help": "", "choices": None,
            "default": "False", "required": False, "nargs": "0", "metavar": None}
    opt = dict(flag, flags=["--y"], default="5", nargs="+")
    ref = _ref([_prog("p", [_cmd("p go", arguments=[flag, opt])])])
    out = _render(ref, "all(box, n => n.tag === 'tr').slice(1).map(n => text(n.children[3]))")
    assert out == ["", "default: 5; nargs: +"]
