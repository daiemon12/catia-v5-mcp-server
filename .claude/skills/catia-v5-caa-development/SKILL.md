---
name: catia-v5-caa-development
description: Build native CATIA V5 CAA workspaces and verify C++ APIs against a target release. Use for CAA/RADE toolchain discovery, native build diagnostics, or looking up CAA interfaces, signatures, framework dependencies, and use cases.
---

# CATIA V5 CAA development

Identify the target CATIA V5 release, relevant service pack or hot fix, and platform from the request or the project. Verify the actual installations and documentation independently. A folder name or the first command on PATH provides a candidate. If several targets remain and the choice affects the result, ask which one to use. A release-independent API overview can still list candidates with their evidence and release labels.

- For compiling or diagnosing a build, use [Native build](references/native-build.md).
- For interfaces, signatures, examples, or cross-release availability, use [CAA API lookup](references/api-lookup.md).

When both are requested, identify the target API first and then compile and link the smallest relevant probe or the requested project. Track documentation, header, build and runtime evidence independently.

For a public contribution, use sources and artifacts designated for that contribution and Dassault Systèmes materials available to you. Keep unrelated workspaces and their source, models and outputs outside the task. Cite vendor documentation without redistributing it. Keep workstation paths and licensing details local.
