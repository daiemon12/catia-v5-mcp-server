# Point-only CAA source contribution

This directory contributes only `catia_caa_demo_create_point` and the native
loading/RunOnce communication required to run it. `CatiaPyBridgeCore.cpp` routes
only that method; no other CAA business implementation is included.

| Directory | Contents |
| --- | --- |
| `caa_workspace/CatiaPyBridgeFramework/` | Point algorithm, coordinate parameters, command and file-bridge sources |
| `caa_workspace/CatiaPyBridgeRuntime/code/dictionary/` | Source command registration |
| `scripts/` | Explicit local configuration, build, runtime synchronization and launch |
| `validation/native-evidence.json` | Contributor-reported historical validation and source hashes |

No DLL, CATPart, vendor SDK, vendor `CATIAV5Level.lvl`, local CATEnv or licence
configuration is committed. Generate proprietary workspace files locally using
the installed matching RADE tools. The bundled Python protocol is under
`catia_mcp/caa/`; a disposable sample can be created using `examples/caa_point/`.

Contributor rancy777 authorized MIT publication of this Point implementation
and its necessary bridge sources; see [LICENSE](LICENSE). These sources were
extracted from the contributor's private Clean package. Its historical build
record identifies commit `214c4d90b2b3dad91317090aede42e9f8a09aa3d` with dirty
changes, not a reproducible clean commit or this contribution branch. No rights
to vendor software or other private CAA business code are conveyed.

The [B30 build for `9e4c5c23`](validation/b30-build-9e4c5c23.md) produced
both DLLs from a clean checkout. The [live B30 SP0 run in #22](https://github.com/daiemon12/catia-v5-mcp-server/issues/22#issuecomment-7899414847)
verified CATIA startup, preview, invalid input rejection, confirmed Point
creation and coordinate read-back. See the [adapter validation status](../../docs/caa-point.md#validation-status)
for the scope of the checks and the untested cases.
