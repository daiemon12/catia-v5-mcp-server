# CATIA 3DEXPERIENCE (experimental)

CATIA 3DEXPERIENCE (often called V6) registers the same COM ProgID as CATIA
V5, `CATIA.Application`, so the server attaches to it the same way. The
object model behind it is different: content lives in the 3DSpace database
and is shown in editors instead of documents. This page describes what the
server supports there today. Support arrives in small steps, each validated
on a live installation; see issue #22, section 5.

## Platform detection

The platform is detected once per connection:

- **3DEXPERIENCE** when the Application exposes both `GetSessionService`
  and `ActiveEditor`, members that only exist in the 3DEXPERIENCE object
  model. The names are resolved with `IDispatch::GetIDsOfNames`; nothing is
  read or called.
- **CATIA V5** in every other case.

The window caption and document names are never used: a V5 document may be
called anything, including `3DEXPERIENCE_migration_test.CATPart`.

To force the platform, start the server with `--platform v5` or
`--platform 3dx`, or set `CATIA_MCP_PLATFORM` (`auto`, `v5`, `3dx`). Run
`catia_diagnose` to see what was detected and why: its `platform` section
lists the detected platform and both member signals.

## What works on 3DEXPERIENCE in this release

The connection layer routes the active Part, its in-work body and the
selection through the active editor:

- A **3D Shape** editor: its ActiveObject is the Part.
- A **3D Part / Physical Product** editor: the Part of the reference's
  3D Shape representation (`RepInstances` → `ReferenceInstanceOf` →
  `GetItem("Part")`).
- The selection is the editor's `Selection`.

Open the 3D Part or 3D Shape in CATIA yourself, then use the Sketcher,
Part Design, Generative Shape Design and Knowledgeware tools on it. They
reach CATIA through this routing, but have not all been validated on a live
3DEXPERIENCE installation yet; the live tables in issue #22 list what has.

If CATIA is busy or still starting when the server attaches, detection is
retried on the next call instead of guessing V5.

## Not yet supported

On 3DEXPERIENCE these tools are refused with `UNSUPPORTED_CAPABILITY`
(`modified: false`) before anything is sent to CATIA. They come in later
pull requests, each with its own live validation:

- Document tools (`catia_new_part`, `catia_open_document`, `catia_save`,
  `catia_list_documents`, ...): 3DEXPERIENCE creates, opens and saves
  through PLM session services, not `Application.Documents`.
- Measurement tools (`catia_measure_distance`, `catia_get_inertia`,
  `catia_get_bounding_box`): 3DEXPERIENCE measures through editor services,
  not the V5 `SPAWorkbench`. The parameter tools of the same module
  (`catia_get_parameters`, `catia_set_parameter`, `catia_update_part`) do
  work.
- Assembly and kinematics tools.
- Drafting and export tools.
- `catia_circ_pattern`, which builds its axis in a temporary V5 document.

The 3DEXPERIENCE-specific fixes for holes, patterns and topology names from
#11 are not part of this release either.
