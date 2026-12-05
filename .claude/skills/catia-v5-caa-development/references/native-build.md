# Native build

## Select the target and toolchain

1. Take the target from the request or the project. Inspect the build entry points, workspace prerequisites and expected native modules. Record the source root, branch, full commit and dirty state. If the project only documents a different target, confirm that a port is in scope before adapting its build scripts.
2. Check the target's [Program Directory](https://www.3ds.com/support/documentation/program-directories/) and release-specific setup instructions for compatible CATIA runtime, CAA API/SDK, RADE build tools, compiler, platform SDK and licensing. Match the actual component levels and target architecture, including relevant service packs or hot fixes. A CATIA runtime installation alone does not establish a working CAA development kit. [Dassault's V5 installation walkthrough](https://www.3ds.com/support/documentation/resource-library/installation-catia-v5-and-caa-api) illustrates one release setup.
3. Resolve the required tools from project configuration, the selected vendor developer shell, installed package metadata or paths provided for this task. In that shell, check each build command and compiler resolved on PATH, using `Get-Command` or `command -v` where applicable, and verify their locations and versions against the intended toolchain. Record the chosen kit and prerequisite workspaces. Resolve project dependencies by their declared versions and integrity checks.
4. A confirmed component mismatch or missing prerequisite blocks a build for that target. State what is missing and continue any independent API lookup. If you can build experimentally but cannot confirm the configuration against vendor requirements, label its result with the actual environment and mark vendor compatibility unverified.

## Compile and verify

1. For review or release evidence, start from the exact source revision in a fresh checkout or build directory with no previous native outputs. Use one process-local environment per target. Generate vendor workspace files and configure prerequisites using the selected release's documented procedure.
2. Use the project wrapper when it supports the target. Otherwise use the target RADE workspace's documented steps and options, including prerequisite resolution when required. Capture the exact command, stdout, stderr, and exit code. Stop before load or deployment unless that step is in scope.
3. Check the log for build-system, compiler, resource-compiler and linker failures and confirm that every expected target was produced by this run. A binary already on disk or an exit code by itself does not establish a successful fresh build. Verify the artifact architecture and the runtime manifest and hashes where available. Record which stages completed.

For missing headers, identify whether the missing file comes from CAA, the platform SDK, the compiler's optional components, or the project. For unresolved symbols or loader errors, check the target architecture, import libraries, declared framework dependencies and actual dependency resolution. For a license error, verify the authorized settings for that target. Keep the failed diagnostic and record any setup correction before retrying.

## Record the evidence

Record the target release and patch level, platform, tool versions, source revision and dirty state, configure and build commands, exit code, output paths and relevant hashes. Distinguish compile/link, runtime staging and tests in a matching CATIA session. If the log is intended for public review, retain diagnostic text and source identity while redacting private paths, usernames and license or server details.
