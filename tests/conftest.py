import pytest

from jira_to_pr import settings
from jira_to_pr.cli import sample_repo
from jira_to_pr.workspace import Workspace


@pytest.fixture
def repo(tmp_path):
    return sample_repo(tmp_path)


@pytest.fixture
def ws(repo):
    workspace = Workspace(repo, "agent/test", settings.load(repo))
    yield workspace
    workspace.close()
