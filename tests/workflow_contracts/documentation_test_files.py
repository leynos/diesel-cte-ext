"""Copy maintained documentation inputs for isolated contract tests.

The documentation regression and generation suites share this filesystem helper
to preserve the same Markdown, lockfile and unusual-path preconditions. Their
pytest fixtures call copy_documented_tree explicitly, and all generated Cargo
files remain temporary text fixtures without launching compilers or installers.
"""

import shutil
from pathlib import Path

from documentation_contracts.loader import DOCUMENTS


def copy_documented_tree(tmp_path: Path, root: Path) -> Path:
    """Copy maintained inputs into a repository fixture with quoted Unicode paths.

    Parameters
    ----------
    tmp_path : Path
        Isolated temporary parent directory supplied by pytest.
    root : Path
        Maintained repository containing the original documentation inputs.

    Returns
    -------
    Path
        Copied repository tree ready for source corruption or generation.

    Raises
    ------
    OSError
        A maintained input cannot be read or copied into the temporary tree.
    """
    # Exercise TOML quoting and non-BMP paths in both generated manifests.
    tmp_path = tmp_path / """team's "café" 🦀"""
    for name in (*DOCUMENTS, "Cargo.toml", "Cargo.lock", "Makefile"):
        destination = tmp_path / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, destination)
    shutil.copytree(root / "examples", tmp_path / "examples")
    return tmp_path
