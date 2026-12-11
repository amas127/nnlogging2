"""Shared ``pyproject.toml`` builders for runner tests."""

from __future__ import annotations

HEADER = "[tool.statelog.test-layers]\n"


def layer(name: str, *lines: str, path: str | None = None) -> str:
    """Return one ``[[...layer]]`` table; ``lines`` are extra TOML lines."""
    body = "".join(f"{line}\n" for line in lines)
    return (
        "[[tool.statelog.test-layers.layer]]\n"
        f'name = "{name}"\npaths = ["{path or f"tests/{name}"}"]\n{body}'
    )
