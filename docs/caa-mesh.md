# Read a CATPart mesh

Build the native module from the same checkout as the server using the
[CAA setup instructions](caa-point.md). A Point-only DLL cannot answer mesh queries.
Use one running CATIA instance and a saved active CATPart. The tool reads its
current in-memory geometry without updating, saving or opening a document.

Call `catia_caa_read_mesh` with the actual PID and path. For a solid, use the
unique root Body name and omit `feature_name`. The adapter uses
`CATIBodyRequest::GetResults` and requires exactly one result with volume cells.
For a trimmed surface, supply a root Geometrical Set and its direct feature.

```json
{
  "catia_process_id": 1234,
  "part_document_path": "C:/Parts/Sample.CATPart",
  "body_name": "Surfaces",
  "feature_name": "Trim.1",
  "sag_mm": 0.5
}
```

The result contains XYZ `vertices` in absolute part millimeters, zero-based
`triangles`, and `faces` with a zero-based `first_triangle`, `count` and
`planar` flag. Each triangle indexes three vertices. Face order is local to
this response. Vertices can repeat across faces, so index equality alone
cannot determine adjacency. This is an approximation and has no persistent
topology IDs. No screenshot, graphics primitive or viewer is created.

The default sag is 0.5 mm (range 0.01 to 100). Larger values yield a coarser
approximation. The bridge refuses more than 4096 faces, 4096 triangles or
12288 vertices. Increase sag or narrow the target if the mesh is too large.
It never silently returns part of the shape. Geometry is sent to the calling
MCP client. Use only models approved for that client.

Solid queries require closed manifold shells. The server reconciles triangle
winding across matching seams and orients each shell outward independently.
An enclosed cavity shell is not classified as a void. Do not infer material
side or exact volume from this approximation. Named surface features can
be open and retain the native winding.
