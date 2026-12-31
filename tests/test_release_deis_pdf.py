from collections.abc import Sequence
from pathlib import Path

import pytest

from scripts.release_deis_pdf import LINK, NAME, TAG, upload

PDF = Path("out") / NAME


def commands_run(*, exists: bool) -> list[list[str]]:
    ran: list[list[str]] = []

    def run(command: Sequence[str]) -> int:
        ran.append(list(command))
        return 0 if exists or command[2] != "view" else 1

    upload(PDF, run)
    return ran


def test_a_first_upload_makes_the_release() -> None:
    _, create = commands_run(exists=False)
    assert create[:4] == ["gh", "release", "create", TAG]
    assert create[-1] == str(PDF)


def test_a_later_upload_replaces_the_file() -> None:
    _, replace, edit = commands_run(exists=True)
    assert replace[:5] == ["gh", "release", "upload", TAG, str(PDF)]
    assert "--clobber" in replace
    assert edit[2] == "edit"


def test_a_failed_upload_stops() -> None:
    with pytest.raises(SystemExit):
        upload(PDF, lambda _: 1)


def test_the_link_has_the_tag_and_name() -> None:
    assert LINK.endswith(f"/{TAG}/{NAME}")
