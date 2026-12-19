"""CATIA COM connection manager for CATIA V5 and CATIA 3DEXPERIENCE.

Manages the connection to CATIA via Windows COM Automation API (win32com).
Supports connecting to a running instance or launching a new one.

Both platforms register the same ProgID, "CATIA.Application". What differs
is the object model behind it:

- CATIA V5 is file based: Application.Documents, ActiveDocument.Part,
  ActiveDocument.Selection.
- CATIA 3DEXPERIENCE shows PLM content in editors:
  Application.ActiveEditor.ActiveObject is the Part (3D Shape level) or a
  root occurrence (3D Part / Physical Product level), and the selection
  belongs to the editor.

The platform is detected once per connection from members that only the
3DEXPERIENCE Application exposes (GetSessionService and ActiveEditor). The
window caption and the document names are never used: a V5 document may be
called anything. Without those members the session is V5. The detection can
be forced with ``--platform`` or ``CATIA_MCP_PLATFORM`` (auto, v5, 3dx).
"""

from __future__ import annotations

import inspect
import logging
import os
from typing import Any

from catia_mcp.automation import ProbeInconclusive, iter_items, name_exists, resolves, safe_get
from catia_mcp.errors import NoActiveDocument, UnsupportedCapability, WrongDocumentType

logger = logging.getLogger("catia_mcp")

# COM imports are deferred to runtime (Windows only)
try:
    import pythoncom
    import win32com.client

    HAS_COM = True
except ImportError:
    HAS_COM = False


PLATFORM_V5 = "v5"
PLATFORM_3DX = "3dx"
PLATFORM_LABELS = {PLATFORM_V5: "CATIA V5", PLATFORM_3DX: "CATIA 3DEXPERIENCE"}
_PLATFORM_ALIASES = {
    "": None,
    "auto": None,
    "v5": PLATFORM_V5,
    "3dx": PLATFORM_3DX,
    "3dexperience": PLATFORM_3DX,
    "v6": PLATFORM_3DX,
}

# Application members that exist only in the 3DEXPERIENCE object model.
# Both must be present: one stray name is not enough to leave the V5 path.
_3DX_APPLICATION_MEMBERS = ("GetSessionService", "ActiveEditor")


def normalize_platform(value: str | None) -> str | None:
    """Map a platform setting to PLATFORM_V5, PLATFORM_3DX or None (auto)."""
    key = (value or "").strip().lower()
    if key not in _PLATFORM_ALIASES:
        raise ValueError(
            f"Unknown CATIA platform '{value}'. Use auto, v5 or 3dx (3DEXPERIENCE)."
        )
    return _PLATFORM_ALIASES[key]


def platform_signals(app: Any) -> dict[str, bool]:
    """Which 3DEXPERIENCE-only Application members this session exposes.

    Names are resolved without being read or invoked (see name_exists).
    """
    return {f"has_{name}": name_exists(app, name) for name in _3DX_APPLICATION_MEMBERS}


def detect_platform(app: Any) -> str:
    """PLATFORM_3DX when every 3DEXPERIENCE-only member resolves, else V5."""
    signals = platform_signals(app)
    return PLATFORM_3DX if all(signals.values()) else PLATFORM_V5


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
    """Manages the connection to CATIA V5 or 3DEXPERIENCE via COM Automation."""

    # Both CATIA V5 and 3DEXPERIENCE register this ProgID.
    CATIA_PROGID = "CATIA.Application"

    def __init__(self, platform: str | None = None) -> None:
        self.app: Any | None = None
        self._initialized_com = False
        self._forced_platform = normalize_platform(
            platform if platform is not None else os.environ.get("CATIA_MCP_PLATFORM")
        )
        # Detected (or forced) on each attach; None while not connected.
        self.platform: str | None = None

    @property
    def is_3dx(self) -> bool:
        if self.platform is None and self.app is not None:
            # Detection was inconclusive on attach (CATIA busy or starting):
            # try again now rather than settle on a guess.
            self._attached()
        return self.platform == PLATFORM_3DX

    @property
    def platform_label(self) -> str:
        return PLATFORM_LABELS.get(self.platform or "", "CATIA V5")

    def _detect_platform(self) -> str:
        if self._forced_platform:
            return self._forced_platform
        return detect_platform(self.app)

    def _attached(self) -> None:
        """Record the platform of the CATIA instance just attached.

        An inconclusive probe leaves the platform unset; is_3dx detects
        again on next use.
        """
        try:
            self.platform = self._detect_platform()
        except ProbeInconclusive as error:
            logger.warning("Platform detection inconclusive, will retry: %s", error)
            self.platform = None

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
            self.platform = None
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
            return f"Already connected to {self.platform_label} ({version})"

        # Initialize COM for this thread
        if not self._initialized_com:
            pythoncom.CoInitialize()
            self._initialized_com = True

        # Phase 1: Try to attach to a running CATIA instance
        try:
            self.app = win32com.client.GetActiveObject(self.CATIA_PROGID)
            self._attached()
            version = self._get_version()
            logger.info("Connected to running %s instance (%s)", self.platform_label, version)
            return f"Connected to running {self.platform_label} instance ({version})"
        except Exception:
            self.app = None
            self.platform = None
            logger.info("No running CATIA instance found, launching new one...")

        # Phase 2: Launch a new CATIA instance
        try:
            self.app = win32com.client.Dispatch(self.CATIA_PROGID)
            self.app.Visible = True
            self._attached()
            version = self._get_version()
            logger.info("Launched new %s instance (%s)", self.platform_label, version)
            return f"Launched new {self.platform_label} instance ({version})"
        except Exception as e:
            self.app = None
            self.platform = None
            raise RuntimeError(
                f"Failed to connect to CATIA V5: {e}\n"
                "Make sure CATIA V5 is installed and licensed on this machine."
            ) from e

    def disconnect(self) -> str:
        """Disconnect from CATIA (does not close CATIA)."""
        label = self.platform_label
        if self.app is not None:
            self.app = None
        self.platform = None
        if self._initialized_com:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass
            self._initialized_com = False
        return f"Disconnected from {label}"

    def ensure_connected(self) -> None:
        """Ensure we have an active CATIA connection, connecting if needed."""
        if not self.is_connected:
            self.connect()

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
        """Get the CATIA V5 Documents collection."""
        self.ensure_connected()
        self.require_v5("Creating, opening and listing documents")
        return self.app.Documents

    def require_v5(self, what: str) -> None:
        """Refuse a V5-only capability on 3DEXPERIENCE before touching CATIA."""
        if self.is_3dx:
            raise UnsupportedCapability(
                f"{what} is not supported on CATIA 3DEXPERIENCE yet by this server "
                "(see docs/3dexperience.md). Nothing was changed.",
                modified=False,
            )

    @property
    def active_document(self) -> Any:
        """The active V5 document, or the active editor on 3DEXPERIENCE.

        Both expose Selection. Document-only members (Name, FullName, Save,
        ExportData, GetWorkbench) do not exist on a 3DEXPERIENCE editor.
        """
        self.ensure_connected()
        if self.is_3dx:
            return self.active_editor
        try:
            return self.app.ActiveDocument
        except Exception:
            raise RuntimeError("No active document in CATIA. Create or open a document first.")

    @property
    def active_window(self) -> Any:
        """Get the active window (exists on both platforms)."""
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

    # ── 3DEXPERIENCE editor access ──

    @property
    def active_editor(self) -> Any:
        """The 3DEXPERIENCE active editor."""
        self.ensure_connected()
        try:
            editor = self.app.ActiveEditor
        except Exception:
            editor = None
        if editor is None:
            raise NoActiveDocument(
                "No active editor in CATIA 3DEXPERIENCE. Open a 3D Part or 3D Shape "
                "in CATIA first.",
                modified=False,
            )
        return editor

    def session_service(self, name: str) -> Any:
        """A 3DEXPERIENCE session service (PLMNewService, PLMOpenService, ...)."""
        self.ensure_connected()
        return self.app.GetSessionService(name)

    def active_object(self) -> Any:
        """The ActiveObject of the 3DEXPERIENCE active editor."""
        editor = self.active_editor
        obj = safe_get(editor, "ActiveObject")
        if obj is None:
            raise NoActiveDocument(
                "The active 3DEXPERIENCE editor shows no object.", modified=False
            )
        return obj

    @staticmethod
    def classify(obj: Any) -> str:
        """Classify a 3DEXPERIENCE editor object: part, drawing, product, other."""
        if obj is None:
            return "none"
        if resolves(obj, "ShapeFactory"):
            return "part"
        if resolves(obj, "Sheets"):
            return "drawing"
        if name_exists(obj, "ReferenceRootOccurrenceOf") or resolves(obj, "RepInstances"):
            return "product"
        return "other"

    @staticmethod
    def _reference_of_root(occurrence: Any) -> Any | None:
        """VPMRootOccurrence.ReferenceRootOccurrenceOf, read or called.

        The member is documented as a method but used as a property in VBA.
        When type information makes pywin32 hand back a bound method, that
        method is called: it is a read-only navigation member. Any other
        value is the reference itself and is never called (a pywin32
        dispatch object is callable, and calling it would invoke its
        default member).
        """
        try:
            value = occurrence.ReferenceRootOccurrenceOf
            if inspect.ismethod(value):
                value = value()
        except Exception:
            return None
        return value

    @staticmethod
    def part_from_reference(reference: Any) -> Any | None:
        """Part of a VPMReference's first 3D Shape representation, if any.

        VPMReference.RepInstances -> VPMRepInstance.ReferenceInstanceOf ->
        VPMRepReference.GetItem("Part"). A reference may hold several
        representations (shape, drawing), so each is tried in order.
        """
        reps = safe_get(reference, "RepInstances")
        if reps is None:
            return None
        try:
            instances = list(iter_items(reps))
        except Exception:
            return None
        for rep_instance in instances:
            rep_ref = safe_get(rep_instance, "ReferenceInstanceOf")
            if rep_ref is None:
                continue
            try:
                part = rep_ref.GetItem("Part")
            except Exception:
                continue
            if part is not None and resolves(part, "ShapeFactory"):
                return part
        return None

    def _part_3dx(self) -> Any:
        obj = self.active_object()
        kind = self.classify(obj)
        if kind == "part":
            # 3D Shape level: the ActiveObject is the Part itself.
            return obj
        if kind == "product":
            # A root occurrence (3D Part / Physical Product level) leads to its
            # reference; a VPMReference is used as it is.
            if name_exists(obj, "ReferenceRootOccurrenceOf"):
                reference = self._reference_of_root(obj)
            else:
                reference = obj
            part = self.part_from_reference(reference) if reference is not None else None
            if part is not None:
                return part
            raise WrongDocumentType(
                "The active editor shows a Physical Product without a 3D Shape "
                "representation of its own. Open the 3D Part or 3D Shape in its own "
                "editor first.",
                modified=False,
            )
        if kind == "drawing":
            raise WrongDocumentType(
                "The active editor shows a Drawing, not a Part. Activate the part's "
                "window first.",
                modified=False,
            )
        raise WrongDocumentType(
            "The active 3DEXPERIENCE editor does not show a 3D Part or 3D Shape.",
            modified=False,
        )

    # ── Document type detection ──

    def get_active_part(self) -> Any:
        """Get the Part object of the active document (V5) or editor (3DX)."""
        if self.is_3dx:
            return self._part_3dx()
        doc = self.active_document
        try:
            return doc.Part
        except Exception:
            raise RuntimeError(
                "Active document is not a Part document. "
                "Open or create a Part document first."
            )

    def get_active_product(self) -> Any:
        """Get the Product object from the active ProductDocument (V5 only)."""
        if self.is_3dx:
            raise UnsupportedCapability(
                "Assembly (Product) tools are not available on CATIA 3DEXPERIENCE "
                "yet: this server release only supports Part editing there.",
                modified=False,
            )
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
