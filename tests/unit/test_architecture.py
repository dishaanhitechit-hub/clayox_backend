from importlinter.cli import lint_imports


def test_import_rules():
    """Engines must not import business modules. Rules are in .importlinter."""
    assert lint_imports(no_cache=True) == 0
