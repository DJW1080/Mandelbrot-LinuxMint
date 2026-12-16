"""User-owned login integration; never changes Cinnamon lock or power settings."""

from contextlib import contextmanager
import os
from pathlib import Path
import tempfile

from . import APP_NAME


def launcher_path():
    root = Path(__file__).resolve().parent.parent
    source_launcher = root / "bin/mandelbot"
    return source_launcher if source_launcher.is_file() else root.parent.parent / "bin/mandelbot"


def autostart_path():
    root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return root / "autostart/mandelbot.desktop"


@contextmanager
def update_autostart(enabled):
    """Restore the original login entry if the settings write fails."""
    path = autostart_path()
    if not enabled and not os.path.lexists(path):
        yield
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".mandelbot-", dir=path.parent) as folder:
        backup = Path(folder) / path.name
        had_entry = os.path.lexists(path)
        if had_entry:
            os.link(path, backup, follow_symlinks=False)
        write_autostart(enabled, path=path)
        try:
            yield
        except Exception:
            if had_entry:
                backup.replace(path)
            else:
                path.unlink(missing_ok=True)
            raise


def desktop_command(executable):
    path = str(executable)
    if any(character in path for character in "\n\r"):
        raise ValueError("The application path cannot contain a newline.")
    path = path.replace("%", "%%")
    quoted = '"' + ''.join('\\' + char if char in '\\"`$' else char for char in path) + '"'
    # GLib checks the executable before expanding desktop-entry percent codes.
    # A stable interpreter keeps the user-owned script path in the argument list,
    # where %% is expanded correctly at launch, including paths containing %.
    return '/usr/bin/python3 ' + quoted.replace('\\', '\\\\') + " --watch"


def write_autostart(enabled, executable=None, path=None):
    path = Path(path) if path is not None else autostart_path()
    if not enabled:
        path.unlink(missing_ok=True)
        return
    command = desktop_command(executable or launcher_path())
    content = (f"[Desktop Entry]\nType=Application\nName={APP_NAME}\n"
               f"Comment=Start the {APP_NAME} idle watcher\n"
               f"Exec={command}\nIcon=mandelbot\nTerminal=false\n"
               "OnlyShowIn=X-Cinnamon;\nX-GNOME-Autostart-enabled=true\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".mandelbot-", delete=False) as output:
            temporary = Path(output.name)
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
