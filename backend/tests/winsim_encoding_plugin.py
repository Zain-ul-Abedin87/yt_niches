"""pytest plugin (-p backend.tests.winsim_encoding_plugin): decode child output the way Windows does.

On Windows, subprocess.run(text=True) with no encoding decodes with the ANSI code page, usually cp1252.
This plugin makes that the default here too, so a test that forgets an explicit encoding fails on any
platform as it would on Windows. Calls that pass an encoding are left alone.

Limits: it only changes the default code page. It does not reproduce Windows' reader threads in
subprocess (where text decoding happens on Windows), console code pages or file locking, so a pass
here is not a Windows result.
"""
import subprocess

_original_run = subprocess.run


def _windows_default_run(*args, **kwargs):
    if (kwargs.get("text") or kwargs.get("universal_newlines")) and not kwargs.get("encoding"):
        kwargs["encoding"] = "cp1252"
    return _original_run(*args, **kwargs)


def pytest_configure(config):
    subprocess.run = _windows_default_run
