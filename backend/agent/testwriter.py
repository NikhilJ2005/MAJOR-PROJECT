"""Business-rule tests written by the Architect, and the rules that keep them honest.

- The Architect writes tests/test_rules.py from its requirements *before* any code exists.
- Before any code exists, the tests are calibrated: they run once against the verified template
  baseline, and a test about plain CRUD that the verified code fails contradicts the contract,
  so it is removed (tests of custom actions are kept; their code does not exist yet).
- If the Reflector believes one of those tests is wrong, a strong-model verdict (the "judge" step
  of the Reflector) decides; a test ruled wrong is removed and logged. The contract tests
  (tests/test_smoke.py) and the spec-derived edge-case tests (tests/test_edge_cases.py) are
  generated without AI and can never be removed.
"""

from __future__ import annotations

import ast
import datetime as dt
import re
from typing import Any

from . import prompts
from .analysis import requirements_text
from .llm import LLMError, Usage, ask, parse_file_blocks
from .state import ProjectSpec

RULE_TESTS = "tests/test_rules.py"
EDGE_TESTS = "tests/test_edge_cases.py"
AI_TEST_FILES = (RULE_TESTS,)


def valid_test_file(source: str) -> bool:
    """Parses as Python and defines at least one test function."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    return any(isinstance(n, ast.FunctionDef) and n.name.startswith("test_") for n in tree.body)


def write_rule_tests(llm: Any, spec: ProjectSpec, stream: Any = None) -> tuple[str | None, Usage]:
    """Ask the Architect for tests/test_rules.py. None if the reply is unusable."""
    system = prompts.RULE_TESTS_SYSTEM.format(helpers=prompts.TEST_HELPERS, contract=prompts.CONTRACT,
                                              today=dt.date.today().isoformat())
    user = prompts.RULE_TESTS_USER.format(
        requirements=requirements_text(spec.requirements),
        spec=spec.model_dump_json(indent=1, exclude={"requirements": True, "entities": {"__all__": {"sample_rows"}}}),
        addresses=addresses(spec),
    )
    # The tests decide what "correct" means for the whole build: worth the strong model.
    text, usage = ask(llm, "strong", system, user, effort="medium", stream=stream)
    source = parse_file_blocks(text).get(RULE_TESTS)
    if not source or not valid_test_file(source):
        return None, usage
    source = connect_helpers(correct_addresses(source, spec), spec)
    return (source if valid_test_file(source) else None), usage


# The fixtures of the generated tests/conftest.py, and the pytest built-ins a rule test may sensibly use.
HELPER_FIXTURES = frozenset({"client", "user_headers", "other_headers", "admin_headers", "login"})
PYTEST_FIXTURES = frozenset({"request", "monkeypatch", "tmp_path", "tmp_path_factory", "caplog", "capsys", "recwarn", "subtests"})


def connect_helpers(source: str, spec: ProjectSpec) -> str:
    """Make every test runnable: import `login` where it is called as a plain function, and remove tests that
    ask for a fixture nobody defines. No repair of the app could ever make those pass."""
    tree = ast.parse(source)
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    own = {f.name for f in functions if any("fixture" in ast.unparse(d) for d in f.decorator_list)}
    known = HELPER_FIXTURES | PYTEST_FIXTURES | own | ({"role_headers"} if spec.roles else set())
    for f in functions:
        params = " ".join(ast.unparse(d) for d in f.decorator_list if "parametrize" in ast.unparse(d))
        needed = [a.arg for a in f.args.args[: len(f.args.args) - len(f.args.defaults)]]
        if f.name.startswith("test_") and any(n not in known and not re.search(rf"\b{n}\b", params) for n in needed):
            source = remove_test(source, f.name)
    return _import_login(source)


def addresses(spec: ProjectSpec) -> str:
    """Every table and action with its address, e.g. "LeaveRequest: /leave_requests/, POST /leave_requests/submit"."""
    lines = []
    for e in spec.entities:
        actions = [f"{a.method} /{e.table}{a.path}" for a in spec.actions_for(e)]
        lines.append(", ".join([f"- {e.name}: /{e.table}/ and /{e.table}/{{item_id}}", *actions]))
    return "\n".join(lines)


def correct_addresses(source: str, spec: ProjectSpec) -> str:
    """Models like to guess: "/LeaveRequest/submit_request" is "/leave_requests/submit". Without this, every such
    test fails with 404 whatever the code does, and has to be argued away one by one."""
    def plain(text: str) -> str:
        return re.sub(r"[_-]", "", text).lower()

    tables = {e.table for e in spec.entities}
    guesses: dict[str, str] = {}
    for e in spec.entities:
        for guess in (e.name, e.name + "s", e.name + "es", e.table):
            guesses.setdefault(plain(guess), e.table)

    def table(m: re.Match[str]) -> str:
        return m[0] if m[1] in tables else f"/{guesses.get(plain(m[1]), m[1])}"

    source = re.sub(r"""(?<=["'])/([A-Za-z][\w-]*)(?=[/"'?])""", table, source)
    for e in spec.entities:
        real = {a.segment for a in spec.actions_for(e)}
        names = {plain(guess): a.segment for a in spec.actions_for(e) for guess in (a.segment, a.name)}

        def action(m: re.Match[str], real: set[str] = real, names: dict[str, str] = names) -> str:
            return m[0] if m[2] in real else m[1] + names.get(plain(m[2]), m[2])

        source = re.sub(rf"""((?<=["'])/{e.table}/(?:{{[^{{}}]+}}/)?)([A-Za-z][\w-]*)(?=["'?/])""", action, source)
    return source


def _import_login(source: str) -> str:
    tree = ast.parse(source)
    defined = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    defined |= {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.Import | ast.ImportFrom) for a in n.names}
    if "login" in defined:
        return source
    for f in (n for n in tree.body if isinstance(n, ast.FunctionDef)):
        uses = any(isinstance(n, ast.Name) and n.id == "login" for n in ast.walk(f))
        if uses and "login" not in {a.arg for a in f.args.args + f.args.kwonlyargs}:
            future = [n.end_lineno for n in tree.body if isinstance(n, ast.ImportFrom) and n.module == "__future__"]
            lines = source.splitlines(keepends=True)
            at = max(future, default=0)
            return "".join([*lines[:at], "from tests.conftest import login\n", *lines[at:]])
    return source


def needs_rule_tests(spec: ProjectSpec) -> bool:
    """Only worth it when there is something beyond plain CRUD to test."""
    return bool(spec.actions) or any(r.kind in ("rule", "permission", "endpoint") for r in spec.requirements)


def touches_action(test_code: str, spec: ProjectSpec) -> bool:
    """Does the test call a custom action (the code the model still has to write)? Pattern actions are verified
    template code, so calibration checks tests about them like CRUD tests."""
    return any(f"/{a.segment}" in test_code for a in spec.actions if a.kind == "custom")


def calibrate(source: str, spec: ProjectSpec, baseline: dict[str, str]) -> tuple[str | None, list[str]]:
    """Run the rule tests against the verified template code; remove CRUD tests that it fails.

    Returns the calibrated file (None when no test is left) and the names of the removed tests.
    """
    from .bughunt import failing_tests
    from .sandbox import get_sandbox

    ok, log = get_sandbox().run_tests({**baseline, RULE_TESTS: source}, spec.stack, [RULE_TESTS])
    if ok:
        return source, []
    removed = []
    for path, name in failing_tests(log):
        code = get_test_source(source, name)
        if path == RULE_TESTS and code is not None and not touches_action(code, spec):
            source = remove_test(source, name)
            removed.append(name)
    return (source if valid_test_file(source) else None), removed


def get_test_source(source: str, name: str) -> str | None:
    """Source code of one test function (`test_x[param]` finds `test_x`)."""
    name = name.split("[", 1)[0]
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(source, node)
    return None


def remove_test(source: str, name: str) -> str:
    """The file without one test function (and its decorators)."""
    name = name.split("[", 1)[0]
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            start = min([d.lineno for d in node.decorator_list] + [node.lineno]) - 1
            return "".join(lines[:start] + lines[node.end_lineno :])
    return source


def parse_dispute(text: str) -> tuple[str, str] | None:
    """`DISPUTE: test_name: reason` from a Reflector reply."""
    m = re.search(r"DISPUTE:\s*(test_[\w\[\]\-.]+)\s*:\s*(.+)", text)
    return (m.group(1), m.group(2).strip()) if m else None


def judge(llm: Any, spec: ProjectSpec, path: str, test: str, test_code: str, argument: str, log: str) -> tuple[bool, str, Usage]:
    """Strong model decides a dispute. Returns (test_is_wrong, reason, usage)."""
    system = prompts.JUDGE_SYSTEM.format(contract=prompts.CONTRACT)
    user = prompts.JUDGE_USER.format(
        requirements=requirements_text(spec.requirements), test=test, path=path,
        test_code=test_code, argument=argument, log=log[-3000:], today=dt.date.today().isoformat(),
    )
    try:
        text, usage = llm.complete("strong", system, user)
    except LLMError as exc:
        return False, f"judge unavailable ({exc})", Usage()
    m = re.search(r"VERDICT:\s*(TEST_WRONG|CODE_WRONG)\s*:?\s*(.*)", text)
    if not m:
        return False, "judge gave no clear verdict; the test stays", usage
    return m.group(1) == "TEST_WRONG", m.group(2).strip(), usage
