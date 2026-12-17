# B30 build evidence for the CAA Point adapter

On 2026-12-05, the Point adapter at `9e4c5c23f06aab53fd1badf4ee67d1e3a55e815c` compiled and linked from a clean checkout. Runtime synchronization and hash verification passed.

The log below uses placeholders for workstation paths. The resource-compiler setup is described in the log. Live CATIA startup and tool behavior are outside this build record.

```text
CATIA V5 B30 CAA Point bridge fresh build
Repository: https://github.com/rancy777/catia-v5-mcp-server
Pull request: https://github.com/daiemon12/catia-v5-mcp-server/pull/8
Branch: codex/caa-point-integration
Commit: 9e4c5c23f06aab53fd1badf4ee67d1e3a55e815c
Source state before build: clean
Source directory: <BUILD_CHECKOUT>
Command: caa/point_bridge/scripts/build_caa_b30.bat (mkmk -a)
Target: win_b64; VS2017 x64 developer environment; MSVC 14.16.27023
nlohmann/json v3.11.3 SHA-256: 9BEA4C8066EF4A1C206B2BE5A36302F8926F7FDC6087AF5D20B417D0CF103EA6
Local resource setup: only under both modules LocalGenerated/win_b64, afxres.h includes SDK winres.h. No tracked source changes.
Build started UTC: 2026-12-05T02:46:00.6848691Z

**********************************************************************
** Visual Studio 2017 Developer Command Prompt v15.9.67
** Copyright (c) 2017 Microsoft Corporation
**********************************************************************
[vcvarsall.bat] Environment initialized for: 'x64'
* mkmk version 5.30.0.19283 64-bit (built Thu, Oct 10, 2019 at 20:00) *
* mkmk runtime path "<CATIA_B30_INSTALL>\win_b64" *
* Operating system Microsoft Windows [Version 10.0.19045.6466] 64-bit *
* mkmk targeting  Windows_NT 64-bit mode (win_b64) *
WARNING: Cannot determine the location of the Java Development Kit v1.8 64-bit folder.
* Microsoft Reference Assemblies detected (C:\Program Files (x86)\Reference Assemblies\Microsoft\Framework\.NETFramework\v4.6.2).
* Microsoft.NET Framework detected (C:\Windows\Microsoft.NET\Framework64\v4.0.30319).
* Microsoft Visual C++ v15.0 detected (C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise\VC) *
**********************************************************************
** Visual Studio 2017 Developer Command Prompt v15.9.67
** Copyright (c) 2017 Microsoft Corporation
**********************************************************************
[vcvarsall.bat] Environment initialized for: 'x64'
* Microsoft Visual Studio v15.0 detected (C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise) *
* Microsoft Visual C++ Tools located (C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise\VC\Tools\MSVC\14.16.27023\bin\Hostx64\x64).
* Microsoft Visual Build Tools located (C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise\MSBuild\15.0\Bin).
* Microsoft.NET Framework Tools located (C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise\MSBuild\15.0\Bin\Roslyn).
* Microsoft Windows Kit v10.0.16299.0 detected (C:\Program Files (x86)\Windows Kits\10) *
* Microsoft Windows Kit Tools located (C:\Program Files (x86)\Windows Kits\10\bin\10.0.16299.0\x64).
* Microsoft Windows SDK detected (C:\Program Files (x86)\Microsoft SDKs\Windows\v10.0A\bin\NETFX 4.6.1 Tools) *
* Microsoft Windows SDK Tools located (C:\Program Files (x86)\Microsoft SDKs\Windows\v10.0A\bin\NETFX 4.6.1 Tools\x64) *
WARNING: Cannot determine the location of the Intel FORTRAN Compiler v16.0.146 folder.
* Version DSx.Dev Visual Compiler: 1.0-1.4 *
## Populating 2 workspace(s) with frameworks and modules ...
## 2 workspace(s) populated with 512 frameworks and 4549 modules.

## start step: CIbuild   at 12/05/2026-10:46:31
# make: CatiaPyBridgeFramework CatiaPyBridgeFramework\IdentityCard\IdentityCard.xml
## end   step: CIbuild   at 12/05/2026-10:46:32

## start step: DataUpdate   at 12/05/2026-10:46:32
# make:  CatiaPyBridgeFramework\IdentityCard\Objects\win_b64\.mkdata.mkb
## end   step: DataUpdate   at 12/05/2026-10:46:32

## start step: DataUpdate   at 12/05/2026-10:46:32
# make:  CatiaPyBridgeFramework\CatiaPyBridgeAddin.m\Objects\win_b64\.mkdata.mkb
# make:  CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m\Objects\win_b64\.mkdata.mkb
## end   step: DataUpdate   at 12/05/2026-10:46:32

## start step: fwcleanup   at 12/05/2026-10:46:32
## end   step: fwcleanup   at 12/05/2026-10:46:32

## start step: headerlist   at 12/05/2026-10:46:32
# make:  CatiaPyBridgeFramework\various\win_b64\HList\PrivateInterfaces.hl
# make:  CatiaPyBridgeFramework\various\win_b64\HList\ProtectedInterfaces.hl
# make:  CatiaPyBridgeFramework\various\win_b64\HList\PublicInterfaces.hl
## end   step: headerlist   at 12/05/2026-10:46:32

## start step: headermap   at 12/05/2026-10:46:32
# make:  CatiaPyBridgeFramework\ImportedInterfaces\win_b64\.HeaderTable.map
## end   step: headermap   at 12/05/2026-10:46:33

## start step: buildtimedata   at 12/05/2026-10:46:33
## end   step: buildtimedata   at 12/05/2026-10:46:39

## start step: fwgrammar   at 12/05/2026-10:46:39
## end   step: fwgrammar   at 12/05/2026-10:46:39

## start step: cppgrammar   at 12/05/2026-10:46:39
# make:  tools\data\mkCAAV5Licensing.cpp.CPP
mkCAAV5Licensing.cpp.CPP
# make:  tools\data\mkCAAV5Licensing.cpp.CPP
mkCAAV5Licensing.cpp.CPP
## end   step: cppgrammar   at 12/05/2026-10:46:40

## start step: headerlist   at 12/05/2026-10:46:40
## end   step: headerlist   at 12/05/2026-10:46:40

## start step: headermap   at 12/05/2026-10:46:40
## end   step: headermap   at 12/05/2026-10:46:40

## start step: grammar1st   at 12/05/2026-10:46:40
## end   step: grammar1st   at 12/05/2026-10:46:40

## start step: typelibgrammar   at 12/05/2026-10:46:40
## end   step: typelibgrammar   at 12/05/2026-10:46:40

## start step: headerruler   at 12/05/2026-10:46:40
## end   step: headerruler   at 12/05/2026-10:46:40

## start step: compilation   at 12/05/2026-10:46:40
# make:  CatiaPyBridgeFramework\CatiaPyBridgeAddin.m: creates the precompiled header
mkmksourceforpch.cpp
# make:  CatiaPyBridgeFramework\CatiaPyBridgeAddin.m\src\CatiaPyBridgeAddin.cpp
CatiaPyBridgeAddin.cpp
# make:  CatiaPyBridgeFramework\CatiaPyBridgeAddin.m\LocalGenerated\win_b64\mkCAAV5Licensing.cpp
mkCAAV5Licensing.cpp
# make:  CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m: creates the precompiled header
mkmksourceforpch.cpp
# make:  CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m\src\CatiaPyBridgeCore.cpp
CatiaPyBridgeCore.cpp
C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise\VC\Tools\MSVC\14.16.27023\include\xlocale(319): warning C4530: 使用了 C++ 异常处理程序，但未启用展开语义。请指定 /EHsc
# make:  CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m\src\CatiaPyBridgeFileBridge.cpp
CatiaPyBridgeFileBridge.cpp
C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise\VC\Tools\MSVC\14.16.27023\include\xlocale(319): warning C4530: 使用了 C++ 异常处理程序，但未启用展开语义。请指定 /EHsc
# make:  CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m\src\CatiaPyBridgeJson.cpp
CatiaPyBridgeJson.cpp
C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise\VC\Tools\MSVC\14.16.27023\include\xlocale(319): warning C4530: 使用了 C++ 异常处理程序，但未启用展开语义。请指定 /EHsc
# make:  CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m\src\CatiaPyBridgeLogger.cpp
CatiaPyBridgeLogger.cpp
C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise\VC\Tools\MSVC\14.16.27023\include\xlocale(319): warning C4530: 使用了 C++ 异常处理程序，但未启用展开语义。请指定 /EHsc
# make:  CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m\src\CatiaPyBridgePointDemo.cpp
CatiaPyBridgePointDemo.cpp
C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise\VC\Tools\MSVC\14.16.27023\include\xlocale(319): warning C4530: 使用了 C++ 异常处理程序，但未启用展开语义。请指定 /EHsc
<CATIA_B30_INSTALL>\.\System\PublicInterfaces\CAT_VARIANT_BOOL.h: warning C4819: 该文件包含不能在当前代码页(936)中表示的字符。请将该文件保存为 Unicode 格式以防止数据丢失
# make:  CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m\src\CatiaPyBridgeRequest.cpp
CatiaPyBridgeRequest.cpp
C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise\VC\Tools\MSVC\14.16.27023\include\xlocale(319): warning C4530: 使用了 C++ 异常处理程序，但未启用展开语义。请指定 /EHsc
# make:  CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m\src\CatiaPyBridgeResponse.cpp
CatiaPyBridgeResponse.cpp
C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise\VC\Tools\MSVC\14.16.27023\include\xlocale(319): warning C4530: 使用了 C++ 异常处理程序，但未启用展开语义。请指定 /EHsc
# make:  CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m\src\CatiaPyBridgeRunOnceCommand.cpp
CatiaPyBridgeRunOnceCommand.cpp
C:\Program Files (x86)\Microsoft Visual Studio\2017\Enterprise\VC\Tools\MSVC\14.16.27023\include\xlocale(319): warning C4530: 使用了 C++ 异常处理程序，但未启用展开语义。请指定 /EHsc
# make:  CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m\LocalGenerated\win_b64\mkCAAV5Licensing.cpp
mkCAAV5Licensing.cpp
## end   step: compilation   at 12/05/2026-10:47:05

## start step: headerlist   at 12/05/2026-10:47:05
## end   step: headerlist   at 12/05/2026-10:47:05

## start step: headermap   at 12/05/2026-10:47:05
## end   step: headermap   at 12/05/2026-10:47:05

## start step: sourceruler   at 12/05/2026-10:47:05
## end   step: sourceruler   at 12/05/2026-10:47:05

## start step: link1st   at 12/05/2026-10:47:05
# make: CatiaPyBridgeFramework\CatiaPyBridgeAddin.m win_b64\code\lib\CatiaPyBridgeAddin.lib
  正在创建库 <BUILD_CHECKOUT>\caa\point_bridge\caa_workspace\.\win_b64\code\lib\CatiaPyBridgeAddin.lib 和对象 <BUILD_CHECKOUT>\caa\point_bridge\caa_workspace\.\win_b64\code\lib\CatiaPyBridgeAddin.exp
# make: CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m win_b64\code\lib\CatiaPyBridgeCmdModule.lib
  正在创建库 <BUILD_CHECKOUT>\caa\point_bridge\caa_workspace\.\win_b64\code\lib\CatiaPyBridgeCmdModule.lib 和对象 <BUILD_CHECKOUT>\caa\point_bridge\caa_workspace\.\win_b64\code\lib\CatiaPyBridgeCmdModule.exp
## end   step: link1st   at 12/05/2026-10:47:05

## start step: link2nd   at 12/05/2026-10:47:05
# make: CatiaPyBridgeFramework\CatiaPyBridgeAddin.m win_b64\code\bin\CatiaPyBridgeAddin.dll
# make: CatiaPyBridgeFramework\CatiaPyBridgeCmdModule.m win_b64\code\bin\CatiaPyBridgeCmdModule.dll
## end   step: link2nd   at 12/05/2026-10:47:09

## start step: runtimedata   at 12/05/2026-10:47:09
## end   step: runtimedata   at 12/05/2026-10:47:09

## start step: dummynls   at 12/05/2026-10:47:09
# make: CatiaPyBridgeFramework CatiaPyBridgeFramework\CNext\resources\msgcatalog\CatiaPyBridgeAddin.CATNls
# make: CatiaPyBridgeFramework CatiaPyBridgeFramework\CNext\resources\msgcatalog\CatiaPyBridgeCommandHeader.CATNls
## end   step: dummynls   at 12/05/2026-10:47:09
Build log retained: <TEMP>\CatiaPyBridge_mkmk_23625_28709.log
Synchronized isolated CatiaPyBridge runtime: <BUILD_CHECKOUT>\caa\point_bridge\caa_workspace\CatiaPyBridgeRuntime

Build wrapper exit code: 0
Build finished UTC: 2026-12-05T02:47:15.2379275Z

Post-build verification: runtime manifest and every recorded runtime file hash verified.
CatiaPyBridgeAddin.dll SHA-256: 6276eb271d5a9d85c4d35ea7034a691ffbd8d3cc2bb1fd7f0ef56007331483fc
CatiaPyBridgeCmdModule.dll SHA-256: 0dd126f4bd920ab4a49739718f9b1be7db6c8066b7736ffcfdb2686600dcaa32
Scope: native build and runtime-file verification. No CATIA session launched.
```
