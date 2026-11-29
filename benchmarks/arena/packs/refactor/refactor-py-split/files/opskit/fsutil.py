"""Working directories."""
import opskit.helpers as h


def workdir(base, *parts):
    """Create and return base/parts, refusing to leave base."""
    return h.ensure_dir(h.safe_join(base, *parts))


def display_path(path):
    return h.normalize_path(path)
