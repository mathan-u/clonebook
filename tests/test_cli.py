def test_version(capsys):
    from clonebook.cli import main
    assert main(["--version"]) == 0
    assert "0.1.0" in capsys.readouterr().out
