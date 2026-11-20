"""Command line entry point; commands live in sibling modules.

Every non-underscore module in this package that defines `register(app)` is
discovered by `build_app()`, so adding a command never edits this file.
"""

import importlib
import pkgutil
import weakref

import typer

import fire_exposure.cli

_groups: weakref.WeakKeyDictionary[typer.Typer, dict[str, typer.Typer]] = (
    weakref.WeakKeyDictionary()
)


def _new_app() -> typer.Typer:
    # Older typer releases default pretty_exceptions_show_locals to True, which
    # would print a failing command's locals (including any DSN password).
    return typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False)


def group(app: typer.Typer, name: str) -> typer.Typer:
    """Return the sub-app `name` of `app`, creating it on first request."""
    subs = _groups.setdefault(app, {})
    if name not in subs:
        sub = _new_app()
        app.add_typer(sub, name=name)
        subs[name] = sub
    return subs[name]


def build_app() -> typer.Typer:
    """Build the CLI, registering the commands of every module in this package."""
    app = _new_app()

    # Typer collapses an app with one command into that command, which would
    # make `fire-exposure migrate --help` fail. A callback keeps it a group.
    @app.callback()
    def _root() -> None:
        """Daily count of WA buildings exposed to active fire."""

    for info in pkgutil.iter_modules(fire_exposure.cli.__path__, "fire_exposure.cli."):
        if info.name.rsplit(".", 1)[-1].startswith("_"):
            continue
        module = importlib.import_module(info.name)
        register = getattr(module, "register", None)
        if not callable(register):
            raise TypeError(f"CLI module {info.name} has no callable register(app)")
        register(app)
    return app


def main() -> None:
    """Console script entry point."""
    build_app()()
