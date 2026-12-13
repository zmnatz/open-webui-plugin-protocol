# The digest of a plugin folder: what `owpp deploy` records in meta.origin, and what tells
# whether a repository's folder has changed since.
import hashlib
from pathlib import Path

# Not part of the plugin that is bundled.
_PLUGIN_NOT_DIGESTED = frozenset({"tests", "__pycache__", ".pytest_cache", ".DS_Store"})


def plugin_folder_digest(folder, names=None) -> str:
    """The sha256 of the files in a plugin folder, by path and content, without its tests.
    `names` are the files to read (paths inside the folder); by default, every file."""
    root, digest = Path(folder), hashlib.sha256()
    if names is None:
        names = [p.relative_to(root).as_posix() for p in root.rglob("*")]
    for name in sorted(names):
        path = root / name
        if path.is_symlink() or not path.is_file():
            continue
        if _PLUGIN_NOT_DIGESTED.intersection(name.split("/")):
            continue
        data = path.read_bytes()
        digest.update(f"{name}\0{len(data)}\0".encode())
        digest.update(data)
    return digest.hexdigest()


# --- end plugin origin library ---
