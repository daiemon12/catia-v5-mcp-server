#pragma once
#include "CatiaPyBridgeJson.h"
#include "CatiaPyBridgeResponse.h"
#include "CATIAlias.h"
#include "CATISpecObject.h"
#include <vector>
namespace {
std::string Utf8(const CATUnicodeString& value)
{
    size_t size = static_cast<size_t>(value.GetLengthInChar()) * 4;
    std::vector<char> buffer(size + 1, '\0');
    value.ConvertToUTF8(&buffer[0], &size);
    return std::string(&buffer[0], size);
}
CATUnicodeString Unicode(const std::string& value)
{
    CATUnicodeString result;
    result.BuildFromUTF8(value.c_str(), value.size());
    return result;
}
std::string Quote(const std::string& value)
{
    return "\"" + CatiaPyBridgeJson::Escape(value) + "\"";
}
std::string Alias(const CATISpecObject_var& spec)
{
    CATIAlias_var alias = spec;
    return alias == NULL_var ? Utf8(spec->GetName()) : Utf8(alias->GetAlias());
}
std::string PathKey(std::string path)
{
    for (size_t i = 0; i < path.size(); ++i)
    {
        if (path[i] == '\\') path[i] = '/';
        if (path[i] >= 'A' && path[i] <= 'Z') path[i] += 'a' - 'A';
    }
    return path;
}
HRESULT Fail(CatiaPyBridgeResponse& response, const char* code,
             const std::string& message, const std::string& stage,
             bool modified = false)
{
    response.SetError(code, message, "{\"failure_stage\":" + Quote(stage) +
        ",\"modified\":" + (modified ? "true" : "false") +
        ",\"saved\":false,\"automatic_retry_allowed\":false}");
    return S_OK;
}
}
