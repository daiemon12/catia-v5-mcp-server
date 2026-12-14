"""Late-bound COM probes shared by the CATIA V5 and 3DEXPERIENCE code paths.

Every helper here only asks whether a member exists or reads a property.
None of them calls a method: a probe that invoked a zero-argument method
could run ``Quit``, ``Close`` or ``Save`` on the user's session.
"""

from __future__ import annotations

import inspect
from typing import Any

# IDispatch::GetIDsOfNames answers for a name the object does not have.
_UNKNOWN_NAME_HRESULTS = frozenset(
    {
        -2147352570,  # DISP_E_UNKNOWNNAME 0x80020006
        -2147352573,  # DISP_E_MEMBERNOTFOUND 0x80020003
    }
)


class ProbeInconclusive(Exception):
    """CATIA did not answer a name probe (busy, starting, call rejected)."""


def _hresult(error: BaseException) -> int | None:
    value = getattr(error, "hresult", None)
    if value is None and error.args and isinstance(error.args[0], int):
        value = error.args[0]
    return value


def name_exists(obj: Any, name: str) -> bool:
    """True when the COM object knows the member *name*.

    On a pywin32 dispatch wrapper this asks ``IDispatch::GetIDsOfNames``,
    which resolves the name without reading or invoking the member, so it
    is safe for methods and properties alike. Only an unknown-name answer
    means the member is absent; any other failure (CATIA busy or still
    starting) raises ProbeInconclusive rather than guessing. Objects without
    ``_oleobj_`` (test doubles) fall back to attribute lookup.
    """
    ole = getattr(obj, "_oleobj_", None)
    if ole is not None:
        try:
            ole.GetIDsOfNames(name)
        except Exception as error:  # classified below
            if _hresult(error) in _UNKNOWN_NAME_HRESULTS:
                return False
            raise ProbeInconclusive(f"{name}: {error}") from error
        return True
    try:
        getattr(obj, name)
    except AttributeError:
        return False
    except Exception:  # noqa: BLE001 -- the member exists but reading it failed
        return True
    return True


def resolves(obj: Any, name: str) -> bool:
    """True when the property ``obj.name`` reads without error."""
    try:
        getattr(obj, name)
    except Exception:  # noqa: BLE001 -- optional COM member probe
        return False
    return True


def safe_get(obj: Any, name: str, default: Any = None) -> Any:
    """Read the property ``obj.name``, or return *default*.

    A member that comes back as a bound method is a method, not a property:
    it is never called, and *default* is returned instead.
    """
    try:
        value = getattr(obj, name)
    except Exception:  # noqa: BLE001 -- optional COM member probe
        return default
    if inspect.ismethod(value) or inspect.isfunction(value):
        return default
    return value


def iter_items(collection: Any):
    """Yield the items of a 1-based CATIA collection."""
    for i in range(1, int(collection.Count) + 1):
        yield collection.Item(i)
