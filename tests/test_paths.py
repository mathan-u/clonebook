from pathlib import Path

from clonebook.paths import data_dir, skip_names, skip_paths


def test_data_dir_per_os(tmp_path):
    assert data_dir("Darwin", {}, tmp_path) == tmp_path / "Library/Application Support/clonebook"
    assert data_dir("Linux", {}, tmp_path) == tmp_path / ".local/share/clonebook"
    assert data_dir("Linux", {"XDG_DATA_HOME": "/x"}, tmp_path) == Path("/x/clonebook")
    assert data_dir("Windows", {"APPDATA": "C:/U/AppData/Roaming"}, tmp_path) == Path(
        "C:/U/AppData/Roaming/clonebook"
    )
    assert data_dir("Linux", {"CLONEBOOK_HOME": "/cb"}, tmp_path) == Path("/cb")


def test_skips():
    assert {"node_modules", ".venv", "venv", ".cache", "__pycache__", "site-packages"} <= skip_names("Linux")
    assert "Library" in skip_names("Darwin") and "AppData" in skip_names("Windows")
    sp = skip_paths(Path("/h"), "Darwin")
    assert Path("/h/.claude/plugins") in sp and Path("/h/.vscode/extensions") in sp


def test_venv_python():
    from clonebook.paths import venv_python
    v = Path(".venv")
    assert venv_python(v, "Windows") == v / "Scripts" / "python.exe"
    assert venv_python(v, "Linux") == v / "bin" / "python"
    assert venv_python(v, "Darwin") == v / "bin" / "python"
