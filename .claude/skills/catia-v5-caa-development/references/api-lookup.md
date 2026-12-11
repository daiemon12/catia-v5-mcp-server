# CAA API lookup

## Identify the API and release

1. Determine the operation, input object or document type, and expected result. Search the public API index by exact symbol when known. For a behavior request, find candidates through the relevant domain, framework, factory or official use case. Distinguish native CAA C++ from Automation/COM and APIs for other product families.
2. Use the matching CAA Encyclopedia or authorized vendor media. Find the release through Dassault's [Developer Guides](https://www.3ds.com/support/documentation/developer-guides), or use the corresponding installed documentation. Check the version label. Use pages from other releases to discover candidate names and carry their release labels into the result.
3. In the reference, check the exact overload, receiver, applicable public API status and restrictions. Use the method documentation and matching use case to verify interface acquisition, documented units, preconditions, ownership, errors and effects where relevant. For visual shape inspection, look for tessellation in the target release. For exact face and edge geometry or adjacency, start with its topology and geometry references.

## Cross-check the SDK

Locate the exact declaration in the target SDK public header. Confirm the namespace or class, overload, parameter and return types, guards, framework and relevant prerequisite modules when documented. Check the declaration against the use site when a project already calls it. Record the documentation and header versions when they differ.

| Evidence available | Report |
| --- | --- |
| Matching reference and target SDK declaration agree | Documented API and target declaration verified. |
| Matching reference only | Documented for that release. Header, linking and runtime remain unverified. |
| Matching target SDK declaration only | Declaration verified. Public API status and usage semantics remain unverified where evidence is missing. |
| Another release, an inaccessible source, or conflicting sources | Report the source or conflict explicitly and leave unsupported claims unverified for the target. |

A search miss means the symbol was not located in the sources checked. For a request spanning multiple releases, apply the same check to each release and report specific signature or availability differences supported by the evidence.

## Validate in proportion to the request

For a lookup-only request, return the exact symbol, signature and release, the framework and header when verified, and a documentation title, section or official link. If compilation is in scope, compile and link a minimal call using the selected SDK and documented workspace dependencies. Record that result separately from behavior tested in a matching CATIA session.
