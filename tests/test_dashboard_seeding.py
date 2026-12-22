"""`apply_cms_config` seeds the scope's dashboards on every CMS the lab supports.

A CMS with versioned dashboards ignores or refuses `Scope.dashboard_configuration`, so the script has
to go through the dashboard service there and may assign the column only on an older CMS.
"""

import ast
import json
import re
from pathlib import Path

import pytest

LAB_DIR = Path(__file__).resolve().parent.parent
APPLY_SCRIPT = (LAB_DIR / "apply_cms_config").read_text()
SEED = next(
    block for block in re.findall(r"<<'PYSCRIPT'\n(.*?)\nPYSCRIPT\n", APPLY_SCRIPT, re.S) if "_seed_dashboard" in block
)


def _writes_the_column(node):
    return isinstance(node, ast.Assign) and any(
        isinstance(target, ast.Attribute) and target.attr == "dashboard_configuration" for target in node.targets
    )


def test_the_scope_column_is_written_only_without_the_dashboard_service():
    tree = ast.parse(SEED)
    guarded = [
        node
        for branch in ast.walk(tree)
        if isinstance(branch, ast.If) and ast.unparse(branch.test) == "dashboards is None"
        for statement in branch.body
        for node in ast.walk(statement)
        if _writes_the_column(node)
    ]
    assert guarded
    assert guarded == [node for node in ast.walk(tree) if _writes_the_column(node)]


def test_dashboards_are_seeded_after_the_role_that_may_write_them():
    assert SEED.index('call_command("bootstrap_admin_role"') < SEED.index("= _seed_dashboard(actor")


@pytest.mark.parametrize(
    "path", sorted(LAB_DIR.glob("scenarios/*/scope/*/dashboard_configuration.json")), ids=lambda p: p.parts[-4]
)
def test_the_dashboard_file_has_what_the_seeding_reads(path):
    config = json.loads(path.read_text())
    routes = [entry["urlPath"] for entry in config["entries"]]
    assert config["version"] == 1
    assert len(set(routes)) == len(routes)
    assert config["mainDashboard"]["urlPath"] in routes
    assert all(isinstance(entry["config"], dict) for entry in config["entries"])
