"""Lab discovery.

Importing this package does nothing. Calling `discover()` imports every module
beside this one and lets each register itself. The core never names a lab, and
adding a lab is adding a file here.
"""

from __future__ import annotations

import importlib
import pkgutil

from app.core import registry
from app.core.errors import LabError
from app.core.registry import Lab
from app.fiction.company import Fiction

#: Set once discovery has run, so repeated calls are cheap and idempotent.
_discovered_for: Fiction | None = None


def discover(fiction: Fiction, *, force: bool = False) -> tuple[Lab, ...]:
    """Import and register every lab module in this package."""
    global _discovered_for
    if not force and _discovered_for == fiction and registry.ids():
        return registry.all_labs()
    if force or (_discovered_for is not None and _discovered_for != fiction):
        registry.clear()

    for module_info in pkgutil.iter_modules(__path__):
        if module_info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{module_info.name}")
        builder = getattr(module, "build", None)
        if builder is None:
            raise LabError(
                f"lab module {module.__name__!r} has no build(fiction) function",
                remedy="every lab module must expose build(fiction) -> Lab and register itself",
            )
        builder(fiction)

    _discovered_for = fiction
    if not registry.ids():
        raise LabError("no labs were registered", remedy="check app/labs for lab modules")
    return registry.all_labs()
