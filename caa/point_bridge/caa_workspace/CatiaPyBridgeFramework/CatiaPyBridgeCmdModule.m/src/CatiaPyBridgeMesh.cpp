#include "CatiaPyBridgeCore.h"
#include "CatiaPyBridgeJson.h"
#include "MeshTarget.h"
#include "CATIGeometricalElement.h"
#include "CATBody.h"
#include "CATFace.h"
#include "CATCellTessellator.h"
#include "CATTessPointIter.h"
#include "CATTessTrianIter.h"
#include "CATError.h"
#include "CATErrorMacros.h"
#include <cmath>
#include <vector>
#include <algorithm>

#include "CATDocument.h"
#include "CATFrmEditor.h"
#include "CATInit.h"
#include "CATIPrtContainer.h"
#include "CATIPartRequest.h"
#include "CATIDescendants.h"
#include "CATIBodyRequest.h"
#include "CATLISTV_CATBaseUnknown.h"
#include <windows.h>

namespace {
CATISpecObject_var ResolveMeshTarget(const CatiaPyBridgeRequest& request) {
    std::string path, root, feature;
    CatiaPyBridgeJson::GetStringValue(request.Params,"part_document_path",path);
    CatiaPyBridgeJson::GetStringValue(request.Params,"body_name",root);
    CatiaPyBridgeJson::GetStringValue(request.Params,"feature_name",feature);
    CATFrmEditor* editor=CATFrmEditor::GetCurrentEditor();
    CATDocument* doc=editor ? editor->GetDocument() : NULL;
    if (!doc || path.empty() || root.empty() || PathKey(Utf8(doc->StorageName()))!=PathKey(path)
        || GetCurrentProcessId()!=CatiaPyBridgeJson::GetDoubleValue(request.Params,"catia_process_id",0)) return NULL_var;
    CATInit_var init=doc;
    if (init==NULL_var) return NULL_var;
    CATIPrtContainer* container=(CATIPrtContainer*)init->GetRootContainer("CATIPrtContainer");
    if (!container) return NULL_var;
    CATIPartRequest_var part=container->GetPart();
    container->Release();
    CATListValCATBaseUnknown_var bodies;
    if (part==NULL_var || FAILED(part->GetDirectBodies("MfDefault3DView",bodies))) return NULL_var;
    CATISpecObject_var target;
    for (int i=1;i<=bodies.Size();++i) {
        CATISpecObject_var item=bodies[i];
        if (item==NULL_var || Alias(item)!=root) continue;
        if (target!=NULL_var) return NULL_var;
        target=item;
    }
    if (target==NULL_var) return NULL_var;
    if (feature.empty()) {
        // A Body is a container. Resolve the unique volumetric result, ignoring sketches.
        CATIBodyRequest_var requestOnBody=target;
        CATListValCATBaseUnknown_var results;
        if (requestOnBody==NULL_var || FAILED(requestOnBody->GetResults("MfDefault3DView",results)))
            return NULL_var;
        CATISpecObject_var solid;
        for (int i=1;i<=results.Size();++i) {
            CATIGeometricalElement_var element=results[i];
            if (element==NULL_var) continue;
            CATBody_var shape=element->GetBodyResult();
            if (shape==NULL_var) continue;
            CATLISTP(CATCell) volumes;
            shape->GetAllCells(volumes,3);
            if (!volumes.Size()) continue;
            if (solid!=NULL_var) return NULL_var;
            solid=results[i];
        }
        return solid;
    }
    CATIDescendants_var children=target;
    if (children==NULL_var) return NULL_var;
    CATISpecObject_var match;
    for (int i=1;i<=children->GetNumberOfChildren();++i) {
        CATISpecObject_var item=children->GetChildAtPosition(i);
        if (item==NULL_var || Alias(item)!=feature) continue;
        if (match!=NULL_var) return NULL_var;
        match=item;
    }
    return match;
}

using Json = nlohmann::json;
struct Mesh {
    Json vertices = Json::array(), triangles = Json::array(), faces = Json::array();
    CATLISTP(CATCell) cells;
    std::vector<bool> seen;
    const char* read(CATBody* body, CATCellTessellator& tess) {
        body->GetAllCells(cells, 2);
        if (!cells.Size()) return "No bounded faces";
        if (cells.Size()>4096) return "Face limit exceeded";
        tess.SetOutputMode(CATTessOutputTriangles);
        for (int i=1;i<=cells.Size();++i) tess.AddFace((CATFace*)cells[i]);
        tess.Run();
        for (int i=1;i<=cells.Size();++i) {
            CATBoolean flat;
            CATTessPointIter* pts=NULL;
            CATTessStripeIter* strips=NULL;
            CATTessFanIter* fans=NULL;
            CATTessPolyIter* polys=NULL;
            CATTessTrianIter* tris=NULL;
            short side=0;
            tess.GetFace((CATFace*)cells[i],flat,&pts,&strips,&fans,&polys,&tris,&side);
            if (!pts || !tris || pts->GetNbPoint()<3 || tris->GetNbTrian()<1)
                return "Incomplete face tessellation";
            const int base=(int)vertices.size(), start=(int)triangles.size();
            const int n=pts->GetNbPoint(), count=tris->GetNbTrian();
            if (n>12288-base || count>4096-start) return "Mesh exceeds budget; increase sag_mm or choose a smaller feature";
            seen.assign(n,false);
            vertices.get_ref<Json::array_t&>().resize(base+n);
            for (;!pts->IsExhausted();pts->GoToNext()) {
                int k=pts->GetPointNu();
                const double* p=pts->GetPointXyz();
                if (k<0 || k>=n || seen[k] || !p || !std::isfinite(p[0]) || !std::isfinite(p[1]) || !std::isfinite(p[2]))
                    return "Invalid tessellation vertex";
                seen[k]=true;
                vertices[base+k]={p[0],p[1],p[2]};
            }
            for (;!tris->IsExhausted();tris->GoToNext()) {
                int ids[3];
                tris->GetTrianNuPts(ids);
                for (int k : ids) if (k<0 || k>=n || !seen[k]) return "Invalid triangle index";
                if ((side==CATSideRight || side==CATSideLeft) && side>0) std::swap(ids[0],ids[2]);
                triangles.push_back({base+ids[0],base+ids[1],base+ids[2]});
                if ((int)triangles.size()>start+count) return "Unexpected triangle count";
            }
            if ((int)triangles.size()!=start+count || std::find(seen.begin(),seen.end(),false)!=seen.end())
                return "Incomplete tessellation";
            faces.push_back({{"first_triangle",start},{"count",count},{"planar",flat!=0}});
        }
        return NULL;
    }
};
}

HRESULT ReadMesh(const CatiaPyBridgeRequest& request, CatiaPyBridgeResponse& response) {
    const double sag=CatiaPyBridgeJson::GetDoubleValue(request.Params,"sag_mm",0.5);
    if (!(sag>=0.01 && sag<=100)) return Fail(response,"INVALID_ARGUMENT","Invalid sag_mm","validate");
    CATIGeometricalElement_var target;
    CATBody_var body;
    Mesh mesh;
    CATCellTessellator tess(sag);
    const char* failure=NULL;
    CATTry {
        target=ResolveMeshTarget(request);
        if (target!=NULL_var) body=target->GetBodyResult();
        if (body==NULL_var) failure="Check PID, saved active CATPart and unique body or direct surface feature name";
        else failure=mesh.read(body,tess);
    }
    CATCatch(CATError,error) {
        Flush(error);
        failure="CATIA failed to read or tessellate geometry";
    }
    CATEndTry;
    if (failure) return Fail(response,"CAA_MESH_FAILED",failure,"mesh");
    Json result={{"modified",false},{"saved",false},{"unit","mm"},{"coordinate_system","part_absolute"},
        {"sag_mm",sag},{"truncated",false},{"vertices",std::move(mesh.vertices)},
        {"triangles",std::move(mesh.triangles)},{"faces",std::move(mesh.faces)}};
    response.SetSuccess(result.dump());
    return S_OK;
}
