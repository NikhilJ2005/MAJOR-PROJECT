import pytest

from agent.analysis import check_coverage
from agent.codegen import render_project
from agent.sandbox import get_sandbox
from agent.state import ProjectSpec
from agent.testwriter import (
    RULE_TESTS,
    addresses,
    connect_helpers,
    correct_addresses,
    get_test_source,
    parse_dispute,
    remove_test,
    valid_test_file,
)
from tests.specs import SHOP

SOURCE = '''import pytest


def test_a(client):
    assert 1


@pytest.mark.parametrize("x", [1, 2])
def test_b(client, x):
    assert x


def test_c(client):
    assert 3
'''


def test_extract_and_remove_one_test():
    assert get_test_source(SOURCE, "test_b[1]").startswith("def test_b")
    out = remove_test(SOURCE, "test_b[2]")
    assert "test_b" not in out and "parametrize" not in out
    assert "def test_a" in out and "def test_c" in out
    assert valid_test_file(out)


def test_invalid_test_files_are_rejected():
    assert not valid_test_file("def test_x(:\n")
    assert not valid_test_file("x = 1\n")


def test_dispute_is_parsed():
    assert parse_dispute("DISPUTE: test_double_checkout: the requirements allow it") == (
        "test_double_checkout", "the requirements allow it")
    assert parse_dispute("DIAGNOSIS: fixed it") is None


def test_coverage_finds_uncovered_requirements():
    spec = ProjectSpec.model_validate(SHOP)
    assert check_coverage(spec) == []
    spec.requirements.append(spec.requirements[0].model_copy(update={"id": "R9"}))
    assert check_coverage(spec) == ["R9"]


LOGIN_TESTS = '''import uuid


def new_user(client):
    return login(client, f"{uuid.uuid4().hex}@example.com")


def test_login_as_a_fixture(client, login):
    assert login(client, "x@example.com")["Authorization"]


def test_login_as_a_function(client):
    assert new_user(client)["Authorization"]


def test_unknown_fixture(client, database):
    assert database
'''


@pytest.mark.parametrize("stack", ["fastapi", "flask", "django"])
def test_ai_written_tests_can_log_in_more_users(stack):
    """`login` works as a fixture and as a function; a test asking for a fixture nobody defines is removed."""
    spec = ProjectSpec.model_validate({**SHOP, "stack": stack})
    source = connect_helpers(LOGIN_TESTS, spec)
    assert "test_unknown_fixture" not in source
    ok, log = get_sandbox().run_tests({**render_project(spec), RULE_TESTS: source}, stack, [RULE_TESTS])
    assert ok and "2 passed" in log, log


def test_own_and_parametrized_arguments_are_kept():
    spec = ProjectSpec.model_validate(SHOP)
    source = "import pytest\n\n\n@pytest.fixture\ndef thing():\n    return 1\n\n\ndef test_own(thing, tmp_path):\n    assert thing\n"
    assert connect_helpers(source, spec) == source
    assert connect_helpers(SOURCE, spec) == SOURCE


def test_guessed_addresses_become_the_real_ones():
    """Seen live: the AI called /LeaveRequest/submit_request, so all of its tests failed with 404."""
    spec = ProjectSpec.model_validate({
        "project_name": "leave", "auth": True, "entities": [
            {"name": "LeaveRequest", "fields": [{"name": "note"}]}, {"name": "Category", "fields": [{"name": "name"}]}],
        "actions": [{"name": "submit_request", "entity": "LeaveRequest", "path": "/submit"},
                    {"name": "approve", "entity": "LeaveRequest", "path": "/{item_id}/approve"}]})
    assert "/leave_requests/submit" in addresses(spec) and "/categories/" in addresses(spec)
    for wrong, right in {
        '"/LeaveRequest/"': '"/leave_requests/"',
        '"/leave-requests/submit_request"': '"/leave_requests/submit"',
        'f"/LeaveRequests/{r[\'id\']}/approve"': 'f"/leave_requests/{r[\'id\']}/approve"',
        "f'/leave_request/{rid}'": "f'/leave_requests/{rid}'",
        '"/category/?name=x"': '"/categories/?name=x"',
        '"/auth/login"': '"/auth/login"', '"/health"': '"/health"', '"/leave_requests/submit"': '"/leave_requests/submit"',
        '"a/LeaveRequest/b"': '"a/LeaveRequest/b"',
    }.items():
        assert correct_addresses(f"client.get({wrong})", spec) == f"client.get({right})"
