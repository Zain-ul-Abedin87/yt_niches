"""The stale-venv check in conftest.py must read only real package names from requirements files."""
from __future__ import annotations

import sys

from backend.tests.requirements_check import missing_requirements, requirement_names


def test_plain_pins_and_comments():
    text = "# comment\nfastapi==0.168.0\n\nSQLAlchemy==2.1.10  # trailing comment\nmcp==2.3.0\n"
    assert requirement_names(text) == ["fastapi", "SQLAlchemy", "mcp"]


def test_pip_directives_are_not_package_names():
    text = "\n".join([
        "-r base.txt", "--requirement other.txt", "-c constraints.txt", "--constraint c.txt",
        "-e .", "--editable ./pkg", "--index-url https://example.invalid/simple",
        "--extra-index-url https://example.invalid/x", "-i https://example.invalid/simple",
        "--find-links ./wheels", "-f ./wheels", "--no-binary :all:", "--only-binary=:all:",
        "--pre", "--trusted-host example.invalid", "--prefer-binary", "--require-hashes",
        "httpx==0.29.0",
    ])
    assert requirement_names(text) == ["httpx"]


def test_extras_markers_urls_paths_and_continuations():
    other = "win32" if sys.platform != "win32" else "linux"
    text = "\n".join([
        "uvicorn[standard]>=0.30",
        f'pywin32==306 ; sys_platform == "{other}"',        # doesn't apply here: not required
        f'tzdata==2025.3 ; sys_platform == "{sys.platform}"',  # applies here
        "mypkg @ https://example.invalid/mypkg-1.0.tar.gz",  # named direct reference: name counts
        "https://example.invalid/anon-1.0.tar.gz",           # bare URL: no name to check
        "git+https://example.invalid/repo.git#egg=thing",
        "./local/pkg", "../wheels/x-1.0-py3-none-any.whl", r"C:\wheels\y.whl",
        "pydantic==2.14.4 \\",
        "    --hash=sha256:0000000000000000000000000000000000000000000000000000000000000000",
        "not a valid requirement !!",
    ])
    assert requirement_names(text) == ["uvicorn", "tzdata", "mypkg", "pydantic"]


def test_missing_requirements_reports_only_absent_packages(tmp_path):
    req = tmp_path / "requirements.txt"
    req.write_text("-r other.txt\npytest\nsurely-not-installed-yti-pkg==1.0\n", encoding="utf-8")
    assert missing_requirements(req) == ["surely-not-installed-yti-pkg"]
