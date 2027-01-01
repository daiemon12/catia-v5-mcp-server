"""CATIA V5 COM Connection Manager.

Manages the connection to CATIA V5 via Windows COM Automation API (win32com).
Supports connecting to a running instance or launching a new one.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

logger = logging.getLogger("catia_mcp")

# COM imports are deferred to runtime (Windows only)
try:
    import pythoncom
    import win32com.client

    HAS_COM = True
except ImportError:
    HAS_COM = False


def _is_part_body(obj: Any) -> bool:
    """Return True if *obj* looks like a CATIA Part Design Body."""
    try:
        return hasattr(obj, "Shapes")
    except Exception:
        return False


def _collection_contains_name(collection: Any, name: str) -> bool:
    """Return True if a 1-based CATIA COM collection contains an item named *name*."""
    if collection is None:
        return False
    try:
        count = collection.Count
    except Exception:
        return False
    for idx in range(1, count + 1):
        try:
            if collection.Item(idx).Name == name:
                return True
        except Exception:
            continue
    return False


def resolve_in_work_body(part: Any) -> Any | None:
    """Return the Part Design Body owning ``part.InWorkObject``, or None."""
    try:
        in_work = part.InWorkObject
    except Exception:
        return None
    if in_work is None:
        return None

    cur = in_work
    for _ in range(5):
        if cur is None or cur is part:
            break
        if _is_part_body(cur):
            return cur
        try:
            cur = cur.Parent
        except Exception:
            break

    try:
        name = in_work.Name
        bodies = part.Bodies
        for i in range(1, bodies.Count + 1):
            body = bodies.Item(i)
            for attr in ("Shapes", "Sketches"):
                if _collection_contains_name(getattr(body, attr, None), name):
                    return body
    except Exception:
        pass
    return None


class CATIAConnection:
    """Manages connection to CATIA V5 via COM Automation."""

    # CATIA V5 COM ProgID
    CATIA_PROGID = "CATIA.Application"

    def __init__(self) -> None:
        self.app: Any | None = None
        self._initialized_com = False

    @property
    def is_connected(self) -> bool:
        """Check if we have an active CATIA connection."""
        if self.app is None:
            return False
        try:
            # Try accessing a property to verify the connection is alive
            _ = self.app.Caption
            return True
        except Exception:
            self.app = None
            return False

    def connect(self) -> str:
        """Connect to CATIA V5. Tries running instance first, then launches new one.

        Returns a status message string.
        """
        if not HAS_COM:
            raise RuntimeError(
                "pywin32 is not installed. Install it with: pip install pywin32\n"
                "Note: This MCP server requires Windows with CATIA V5 installed."
            )

        if self.is_connected:
            version = self._get_version()
            return f"Already connected to CATIA V5 ({version})"

        # Initialize COM for this thread
        if not self._initialized_com:
            pythoncom.CoInitialize()
            self._initialized_com = True

        # Phase 1: Try to attach to a running CATIA instance
        try:
            self.app = win32com.client.GetActiveObject(self.CATIA_PROGID)
            version = self._get_version()
            logger.info("Connected to running CATIA V5 instance (%s)", version)
            return f"Connected to running CATIA V5 instance ({version})"
        except Exception:
            logger.info("No running CATIA instance found, launching new one...")

        # Phase 2: Launch a new CATIA instance
        try:
            self.app = win32com.client.Dispatch(self.CATIA_PROGID)
            self.app.Visible = True
            version = self._get_version()
            logger.info("Launched new CATIA V5 instance (%s)", version)
            return f"Launched new CATIA V5 instance ({version})"
        except Exception as e:
            self.app = None
            raise RuntimeError(
                f"Failed to connect to CATIA V5: {e}\n"
                "Make sure CATIA V5 is installed and licensed on this machine."
            ) from e

    def disconnect(self) -> str:
        """Disconnect from CATIA V5 (does not close CATIA)."""
        if self.app is not None:
            self.app = None
        if self._initialized_com:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass
            self._initialized_com = False
        return "Disconnected from CATIA V5"

    def attach_caa(self, expected_pid: int) -> Any:
        """Attach only to one verified existing CNEXT, reusing this connection.

        Called on the same STA worker as every other COM operation. Native CAA
        additionally verifies exact PID and active document before mutation.
        """
        if not HAS_COM:
            raise RuntimeError("CAA requires Windows, pywin32 and an existing CATIA instance")
        import pywintypes
        import win32api
        import win32con
        import win32process

        pids = []
        for pid in win32process.EnumProcesses():
            handle = None
            try:
                handle = win32api.OpenProcess(
                    win32con.PROCESS_QUERY_INFORMATION | win32con.PROCESS_VM_READ, False, pid
                )
                if Path(win32process.GetModuleFileNameEx(handle, 0)).name.casefold() == "cnext.exe":
                    pids.append(pid)
            except (OSError, pywintypes.error):
                continue
            finally:
                if handle is not None:
                    win32api.CloseHandle(handle)
        if pids != [expected_pid]:
            raise ValueError(
                f"Exactly one CNEXT matching PID {expected_pid} is required; found {pids}"
            )
        if not self._initialized_com:
            pythoncom.CoInitialize()
            self._initialized_com = True
        if not self.is_connected:
            self.app = win32com.client.GetActiveObject(self.CATIA_PROGID)
        _ = self.app.Documents.Count
        return self.app

    def ensure_connected(self) -> None:
        """Ensure we have an active CATIA connection, connecting if needed."""
        if not self.is_connected:
            self.connect()

    @contextmanager
    def suppress_alerts(self) -> Iterator[None]:
        """Temporarily disable CATIA file alerts during a COM tool call.

        File overwrite, save, and close confirmation dialogs block the
        single-threaded STA COM worker indefinitely until the caller times out.
        Restores the prior DisplayFileAlerts flag on exit (including on
        exceptions). Does not suppress non-file dialogs such as update or
        license prompts.
        """
        app = self.app
        if app is None:
            yield
            return
        previous: Any = None
        changed = False
        try:
            previous = app.DisplayFileAlerts
            app.DisplayFileAlerts = False
            changed = True
        except Exception:
            pass
        try:
            yield
        finally:
            if changed:
                try:
                    app.DisplayFileAlerts = previous
                except Exception:
                    pass

    def _get_version(self) -> str:
        """Get CATIA version string."""
        try:
            # CATIA V5 exposes SystemService.Environ or Caption
            caption = self.app.Caption
            return caption if caption else "unknown version"
        except Exception:
            return "unknown version"

    # ── Helper properties for quick access to CATIA objects ──

    @property
    def documents(self) -> Any:
        """Get the CATIA Documents collection."""
        self.ensure_connected()
        return self.app.Documents

    @property
    def active_document(self) -> Any:
        """Get the active CATIA document."""
        self.ensure_connected()
        try:
            return self.app.ActiveDocument
        except Exception:
            raise RuntimeError("No active document in CATIA. Create or open a document first.")

    @property
    def active_window(self) -> Any:
        """Get the active window (CATIA V5 has no ActiveEditor)."""
        self.ensure_connected()
        return self.app.ActiveWindow

    @property
    def hso(self) -> Any:
        """Get the Highlighted Set of Objects (selection)."""
        self.ensure_connected()
        return self.active_document.Selection

    def refresh_display(self) -> None:
        """Refresh the CATIA 3D view."""
        try:
            self.active_window.ActiveViewer.Reframe()
        except Exception:
            pass

    # ── Document type detection ──

    def get_active_part(self) -> Any:
        """Get the Part object from the active PartDocument."""
        doc = self.active_document
        try:
            return doc.Part
        except Exception:
            raise RuntimeError(
                "Active document is not a Part document. "
                "Open or create a Part document first."
            )

    def get_active_product(self) -> Any:
        """Get the Product object from the active ProductDocument."""
        doc = self.active_document
        try:
            return doc.Product
        except Exception:
            raise RuntimeError(
                "Active document is not a Product document. "
                "Open or create an Assembly (Product) document first."
            )

    def get_active_part_body(self) -> Any:
        """Get the active Part Design Body from the active Part document.

        Returns the body that is currently 'in work': the InWorkObject itself
        when it is a Body, or the owning Body when the InWorkObject is a solid
        feature or Sketch inside a Body. Falls back to ``part.MainBody`` when
        the InWorkObject is a Geometrical Set (GSD) element or unset.
        """
        part = self.get_active_part()
        body = resolve_in_work_body(part)
        return body if body is not None else part.MainBody

    def get_origin_elements(self) -> dict[str, Any]:
        """Get the origin planes (XY, YZ, ZX) from the active Part."""
        part = self.get_active_part()
        origin = part.OriginElements
        return {
            "xy": origin.PlaneXY,
            "yz": origin.PlaneYZ,
            "zx": origin.PlaneZX,
        }
