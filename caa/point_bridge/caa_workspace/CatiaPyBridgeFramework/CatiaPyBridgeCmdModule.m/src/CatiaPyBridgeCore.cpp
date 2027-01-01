#include "CatiaPyBridgeCore.h"
#include "CatiaPyBridgePointDemo.h"
HRESULT ReadMesh(const CatiaPyBridgeRequest&, CatiaPyBridgeResponse&);
HRESULT CatiaPyBridgeCore::Execute(const CatiaPyBridgeRequest& request, CatiaPyBridgeResponse& response)
{
    response.JobId = request.JobId;
    response.Method = request.Method;
    if (request.Method == "catia_caa_demo_create_point")
        return CatiaPyBridgePointDemo::CreatePoint(request, response);
    if (request.Method == "catia_caa_read_mesh") return ReadMesh(request, response);
    response.SetError("CAA_UNKNOWN_METHOD", "Unsupported CAA method",
        "{\"failure_stage\":\"dispatch\",\"modified\":false,\"automatic_retry_allowed\":false}");
    return S_OK;
}
