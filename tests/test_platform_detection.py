"""Platform detection (CATIA V5 or 3DEXPERIENCE) and 3DEXPERIENCE part routing.

Detection must never take a V5 session for 3DEXPERIENCE because of a window
caption or a document name, and must not invoke anything while probing.
"""

import asyncio
from types import SimpleNamespace

import pytest

import catia_mcp.connection as connection_module
from catia_mcp.automation import name_exists, safe_get
from catia_mcp.connection import CATIAConnection, detect_platform, normalize_platform
from catia_mcp.errors import NoActiveDocument, UnsupportedCapability, WrongDocumentType
from catia_mcp.server import CATIAMCPServer, parse_args

MIGRATION_CAPTION = "CATIA V5 - [3DEXPERIENCE_migration_test.CATPart]"


@pytest.fixture(autouse=True)
def _no_platform_env(monkeypatch):
    monkeypatch.delenv("CATIA_MCP_PLATFORM", raising=False)


# ── Doubles ──


DISP_E_UNKNOWNNAME = -2147352570
RPC_E_CALL_REJECTED = -2147418111


class FakeComError(Exception):
    """Stands in for pythoncom.com_error(hresult, text, excepinfo, argerr)."""

    def __init__(self, hresult, text="COM error"):
        super().__init__(hresult, text, None, None)
        self.hresult = hresult


class FakeOle:
    """IDispatch double: resolves names, records every Invoke."""

    def __init__(self, names, busy=()):
        self.names = set(names)
        self.busy = set(busy)
        self.invoked = []

    def GetIDsOfNames(self, name):
        if name in self.busy:
            raise FakeComError(RPC_E_CALL_REJECTED, "Call was rejected by callee.")
        if name not in self.names:
            raise FakeComError(DISP_E_UNKNOWNNAME, "Unknown name.")
        return 1000 + sorted(self.names).index(name)

    def Invoke(self, *args):
        self.invoked.append(args)
        raise AssertionError("a probe must not invoke anything")


class DispatchApp:
    """pywin32-like wrapper: members are only reachable through _oleobj_."""

    def __init__(self, names, caption="CATIA", busy=(), **members):
        self._oleobj_ = FakeOle(names, busy)
        self.Caption = caption
        for key, value in members.items():
            setattr(self, key, value)


class CallableDispatch:
    """Like a pywin32 CDispatch: callable, and calling it invokes the
    default member (DISPID_VALUE), which a probe must never do."""

    def __init__(self, **members):
        self.calls = 0
        for key, value in members.items():
            setattr(self, key, value)

    def __call__(self, *args):
        self.calls += 1
        raise TypeError("This dispatch object does not have a default method")


def v5_app(release=20, caption="CATIA V5"):
    part = SimpleNamespace(Name="Part1", ShapeFactory=SimpleNamespace())
    doc = SimpleNamespace(Part=part, Selection="v5-selection")
    return SimpleNamespace(
        Caption=caption,
        SystemConfiguration=SimpleNamespace(Version=5, Release=release, ServicePack=6),
        ActiveDocument=doc,
        ActiveWindow=SimpleNamespace(),
    )


class Coll:
    def __init__(self, items):
        self.items = list(items)

    @property
    def Count(self):
        return len(self.items)

    def Item(self, index):
        return self.items[index - 1]


class App3DX:
    Caption = "CATIA"

    def __init__(self, active_object=None, editor=True):
        self.SystemConfiguration = SimpleNamespace(Version=6, Release=428, ServicePack=6)
        self.ActiveEditor = (
            SimpleNamespace(ActiveObject=active_object, Selection="3dx-selection")
            if editor
            else None
        )
        self.ActiveWindow = SimpleNamespace()
        self.services = []

    def GetSessionService(self, *args):
        self.services.append(args)  # any call, with or without arguments
        return SimpleNamespace(name=args[0] if args else None)


def make_part(name="Shape1"):
    return SimpleNamespace(Name=name, ShapeFactory=SimpleNamespace())


def reference_with(*reps):
    return SimpleNamespace(RepInstances=Coll(reps))


def rep_instance(item):
    return SimpleNamespace(
        ReferenceInstanceOf=SimpleNamespace(GetItem=lambda key: item if key == "Part" else None)
    )


def connected(app, platform=None):
    conn = CATIAConnection(platform=platform)
    conn.app = app
    conn._attached()
    return conn


def patch_com(monkeypatch, app):
    monkeypatch.setattr(connection_module, "HAS_COM", True)
    monkeypatch.setattr(
        connection_module,
        "pythoncom",
        SimpleNamespace(CoInitialize=lambda: None, CoUninitialize=lambda: None),
        raising=False,
    )
    monkeypatch.setattr(
        connection_module,
        "win32com",
        SimpleNamespace(client=SimpleNamespace(GetActiveObject=lambda progid: app)),
        raising=False,
    )


# ── Detection ──


def test_v5_with_3dexperience_in_the_caption_is_v5():
    """Review of #11: a V5 document named after 3DEXPERIENCE stays V5."""
    app = v5_app(caption=MIGRATION_CAPTION)
    conn = connected(app)
    assert conn.platform == "v5"
    assert conn.get_active_part() is app.ActiveDocument.Part
    assert conn.hso == "v5-selection"


@pytest.mark.parametrize("release", [20, 21, 30])
def test_v5_session_is_still_detected_as_v5_on_connect(monkeypatch, release):
    app = v5_app(release=release)
    patch_com(monkeypatch, app)
    conn = CATIAConnection()
    message = conn.connect()
    assert conn.platform == "v5" and not conn.is_3dx
    assert message == "Connected to running CATIA V5 instance (CATIA V5)"
    assert conn.connect() == "Already connected to CATIA V5 (CATIA V5)"
    assert conn.disconnect() == "Disconnected from CATIA V5"
    assert conn.platform is None


def test_3dexperience_session_is_detected_on_connect(monkeypatch):
    app = App3DX(active_object=make_part())
    patch_com(monkeypatch, app)
    conn = CATIAConnection()
    assert conn.connect() == "Connected to running CATIA 3DEXPERIENCE instance (CATIA)"
    assert conn.is_3dx
    assert app.services == []  # GetSessionService was resolved, never called
    assert conn.disconnect() == "Disconnected from CATIA 3DEXPERIENCE"
    assert conn.platform is None


@pytest.mark.parametrize(
    "names, expected",
    [
        ({"Caption", "Documents", "ActiveDocument"}, "v5"),
        ({"Caption", "GetSessionService"}, "v5"),  # one stray name is not enough
        ({"Caption", "ActiveEditor"}, "v5"),
        ({"Caption", "GetSessionService", "ActiveEditor"}, "3dx"),
    ],
)
def test_detection_resolves_names_without_invoking(names, expected):
    app = DispatchApp(names, caption="3DEXPERIENCE R2024x")
    assert detect_platform(app) == expected
    assert app._oleobj_.invoked == []


def test_detection_ignores_caption_and_unreadable_configuration():
    class Broken:
        Caption = "3DEXPERIENCE"

        @property
        def SystemConfiguration(self):
            raise RuntimeError("no configuration")

    assert detect_platform(Broken()) == "v5"


def test_member_whose_read_fails_still_counts_as_present():
    calls = []

    class Busy:
        @property
        def ActiveEditor(self):
            raise RuntimeError("call rejected by callee")

        def GetSessionService(self, *args):
            calls.append(args)

        def Quit(self, *args):
            calls.append(("Quit", *args))

    assert detect_platform(Busy()) == "3dx"
    assert calls == []


def test_rejected_name_probe_is_retried_instead_of_guessing_v5():
    app = DispatchApp(
        {"Caption", "GetSessionService", "ActiveEditor"}, busy={"ActiveEditor"}
    )
    conn = CATIAConnection()
    conn.app = app
    conn._attached()
    assert conn.platform is None  # inconclusive, not V5
    app._oleobj_.busy.clear()  # CATIA answers again
    assert conn.is_3dx
    assert conn.platform == "3dx"
    assert app._oleobj_.invoked == []


def test_migration_caption_through_connect_on_a_dispatch_wrapper(monkeypatch):
    """The reviewer's exact case, through connect() and GetIDsOfNames."""
    part = SimpleNamespace(Name="Part1")
    app = DispatchApp(
        {"Caption", "Documents", "ActiveDocument", "SystemConfiguration"},
        caption=MIGRATION_CAPTION,
        SystemConfiguration=SimpleNamespace(Version=5, Release=20, ServicePack=7),
        ActiveDocument=SimpleNamespace(Part=part),
    )
    patch_com(monkeypatch, app)
    conn = CATIAConnection()
    assert conn.connect() == f"Connected to running CATIA V5 instance ({MIGRATION_CAPTION})"
    assert conn.platform == "v5"
    assert conn.get_active_part() is part
    assert app._oleobj_.invoked == []


def test_lost_connection_resets_platform():
    app = App3DX(active_object=make_part())
    conn = connected(app)
    assert conn.is_3dx

    class Gone:
        @property
        def Caption(self):
            raise RuntimeError("RPC server unavailable")

    conn.app = Gone()
    assert not conn.is_connected
    assert conn.platform is None


# ── Overrides ──


def test_forced_platform_wins_over_detection():
    assert connected(App3DX(active_object=make_part()), platform="v5").platform == "v5"
    assert connected(v5_app(), platform="3dx").platform == "3dx"


def test_platform_environment_variable(monkeypatch):
    monkeypatch.setenv("CATIA_MCP_PLATFORM", "3DEXPERIENCE")
    assert connected(v5_app()).platform == "3dx"
    monkeypatch.setenv("CATIA_MCP_PLATFORM", "auto")
    assert connected(v5_app()).platform == "v5"


@pytest.mark.parametrize(
    "value, expected",
    [(None, None), ("", None), ("auto", None), ("V5", "v5"), ("3dx", "3dx"), ("v6", "3dx")],
)
def test_normalize_platform(value, expected):
    assert normalize_platform(value) == expected


def test_unknown_platform_is_refused():
    with pytest.raises(ValueError, match="Unknown CATIA platform"):
        CATIAConnection(platform="v7")


def test_platform_command_line_option(monkeypatch):
    assert parse_args([]).platform is None
    assert parse_args(["--platform", "3dx"]).platform == "3dx"
    assert parse_args(["--platform", "v6"]).platform == "v6"
    with pytest.raises(SystemExit):
        parse_args(["--platform", "v7"])
    monkeypatch.setenv("CATIA_MCP_PLATFORM", "V5R21")
    with pytest.raises(SystemExit):  # a clean usage error, not a traceback
        parse_args([])


# ── 3DEXPERIENCE routing ──


def test_3d_shape_editor_returns_its_part():
    part = make_part()
    app = App3DX(active_object=part)
    conn = connected(app)
    assert conn.get_active_part() is part
    assert conn.hso == "3dx-selection"
    assert conn.active_document is app.ActiveEditor


def test_root_occurrence_resolves_the_shape_representation():
    part = make_part()
    drawing = SimpleNamespace(Sheets=SimpleNamespace())
    reference = reference_with(rep_instance(drawing), rep_instance(part))

    class RootOccurrence:
        # With type information pywin32 exposes this member as a bound method.
        def ReferenceRootOccurrenceOf(self):
            return reference

    conn = connected(App3DX(active_object=RootOccurrence()))
    assert conn.get_active_part() is part


def test_root_occurrence_property_is_read_never_called():
    """pywin32 returns the reference as a callable dispatch object; calling
    it would invoke its default member."""
    part = make_part()
    reference = CallableDispatch(RepInstances=Coll([rep_instance(part)]))
    root = SimpleNamespace(ReferenceRootOccurrenceOf=reference)
    conn = connected(App3DX(active_object=root))
    assert conn.get_active_part() is part
    assert reference.calls == 0


def test_product_without_shape_is_wrong_document_type():
    root = SimpleNamespace(ReferenceRootOccurrenceOf=reference_with())
    conn = connected(App3DX(active_object=root))
    with pytest.raises(WrongDocumentType, match="without a 3D Shape") as error:
        conn.get_active_part()
    assert error.value.modified is False


def test_drawing_editor_is_wrong_document_type():
    conn = connected(App3DX(active_object=SimpleNamespace(Sheets=SimpleNamespace())))
    with pytest.raises(WrongDocumentType, match="Drawing"):
        conn.get_active_part()


def test_no_editor_is_no_active_document():
    conn = connected(App3DX(editor=False))
    with pytest.raises(NoActiveDocument, match="No active editor"):
        conn.get_active_part()


def test_empty_editor_is_no_active_document():
    conn = connected(App3DX(active_object=None))
    with pytest.raises(NoActiveDocument, match="shows no object"):
        conn.get_active_part()


def test_assembly_tools_are_unsupported_on_3dexperience():
    conn = connected(App3DX(active_object=make_part()))
    with pytest.raises(UnsupportedCapability):
        conn.get_active_product()


def test_in_work_body_resolution_is_shared_with_v5():
    body = SimpleNamespace(Name="Body.2", Shapes=SimpleNamespace(Count=0))
    part = make_part()
    part.InWorkObject = body
    part.MainBody = SimpleNamespace(Name="PartBody")
    conn = connected(App3DX(active_object=part))
    assert conn.get_active_part_body() is body


# ── Probes never call methods ──


def test_safe_get_never_calls_a_method():
    calls = []

    class Doc:
        def Close(self):
            calls.append("Close")

    assert safe_get(Doc(), "Close", "default") == "default"
    assert calls == []


def test_name_exists_on_a_dispatch_wrapper_does_not_invoke():
    app = DispatchApp({"Quit"})
    assert name_exists(app, "Quit")
    assert not name_exists(app, "Missing")
    assert app._oleobj_.invoked == []


# ── Server ──


def test_typed_failure_keeps_its_code_and_unknown_modification(monkeypatch):
    async def run():
        server = CATIAMCPServer()
        monkeypatch.setattr(server.connection, "ensure_connected", lambda: None)

        def execute(name, arguments):
            raise WrongDocumentType("The active editor shows a Drawing, not a Part.")

        monkeypatch.setattr(server.document_tools, "execute", execute)
        try:
            result = await server.call_tool("catia_new_part", {})
            assert result.isError
            assert result.structuredContent["code"] == "WRONG_DOCUMENT_TYPE"
            assert result.structuredContent["effects"]["modified"] is None
        finally:
            await server.close()

    asyncio.run(run())


def test_server_keeps_its_name_and_tool_count_with_a_platform():
    server = CATIAMCPServer(platform="3dx")
    try:
        assert server.server.name == "catia-v5-mcp"
        assert len(server._tool_router) == 111
        assert server.connection._forced_platform == "3dx"
    finally:
        asyncio.run(server.close())


# ── Diagnostics ──


def test_diagnose_reports_platform_and_skips_v5_only_probes():
    import json

    from catia_mcp.tools.diagnostics import DiagnosticsTools

    conn = connected(App3DX(active_object=make_part()))
    conn.ensure_connected = lambda: None
    report = json.loads(DiagnosticsTools(conn).execute("catia_diagnose", {}))
    assert report["platform"]["detected"] == "3dx"
    assert report["platform"]["signals"] == {
        "has_GetSessionService": True,
        "has_ActiveEditor": True,
    }
    assert report["catia"]["release"] == 428
    assert "skipped" in report["workbenches"]
    assert "skipped" in report["factories"]["measurable"]
    assert report["factories"]["shape_factory"]["factory"] == "available"


def test_diagnose_on_v5_keeps_the_v5_probes():
    import json

    from catia_mcp.tools.diagnostics import DiagnosticsTools

    conn = connected(v5_app(caption=MIGRATION_CAPTION))
    conn.ensure_connected = lambda: None
    report = json.loads(DiagnosticsTools(conn).execute("catia_diagnose", {}))
    assert report["platform"]["detected"] == "v5"
    assert report["platform"]["signals"]["has_ActiveEditor"] is False
    assert "SPAWorkbench" in report["workbenches"]
    assert "skipped" not in report["factories"].get("measurable", {})


# ── V5-only tool families on 3DEXPERIENCE ──


@pytest.mark.parametrize(
    "tool, arguments",
    [
        ("catia_new_part", {}),
        ("catia_list_documents", {}),
        ("catia_get_active_document_info", {}),
        ("catia_get_inertia", {}),
        ("catia_list_components", {}),
        ("catia_new_drawing", {}),
    ],
)
def test_v5_only_tools_are_refused_on_3dexperience(monkeypatch, tool, arguments):
    async def run():
        server = CATIAMCPServer()
        server.connection.app = App3DX(active_object=make_part())
        server.connection.platform = "3dx"
        monkeypatch.setattr(server.connection, "ensure_connected", lambda: None)
        module = server._tool_router[tool]
        monkeypatch.setattr(module, "execute", lambda *a: pytest.fail("tool ran"))
        try:
            result = await server.call_tool(tool, arguments)
            assert result.isError
            assert result.structuredContent["code"] == "UNSUPPORTED_CAPABILITY"
            assert result.structuredContent["effects"]["modified"] is False
        finally:
            await server.close()

    asyncio.run(run())


def test_v5_only_tools_still_run_on_v5(monkeypatch):
    async def run():
        server = CATIAMCPServer()
        server.connection.app = v5_app()
        server.connection.platform = "v5"
        monkeypatch.setattr(server.connection, "ensure_connected", lambda: None)
        monkeypatch.setattr(server.document_tools, "execute", lambda *a: "ran")
        try:
            result = await server.call_tool("catia_list_documents", {})
            assert not result.isError and result.content[0].text == "ran"
        finally:
            await server.close()

    asyncio.run(run())


def test_documents_and_circular_pattern_refuse_3dexperience_before_any_call():
    app = App3DX(active_object=make_part())
    conn = connected(app)
    with pytest.raises(UnsupportedCapability) as error:
        _ = conn.documents
    assert error.value.modified is False

    from catia_mcp.tools.part_design import PartDesignTools

    tools = PartDesignTools(conn)
    conn.ensure_connected = lambda: None
    with pytest.raises(UnsupportedCapability):
        tools.execute("catia_circ_pattern", {"count": 3})


@pytest.mark.parametrize("tool", ["catia_get_parameters", "catia_update_part"])
def test_part_parameter_tools_run_on_3dexperience(monkeypatch, tool):
    async def run():
        server = CATIAMCPServer()
        server.connection.app = App3DX(active_object=make_part())
        server.connection.platform = "3dx"
        monkeypatch.setattr(server.connection, "ensure_connected", lambda: None)
        monkeypatch.setattr(server.measurement_tools, "execute", lambda *a: "ran")
        try:
            result = await server.call_tool(tool, {})
            assert not result.isError and result.content[0].text == "ran"
        finally:
            await server.close()

    asyncio.run(run())
