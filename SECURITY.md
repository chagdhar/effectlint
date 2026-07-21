# Security policy

## Supported versions

| Version | Supported |
|---|---|
| 0.2.x | Yes |
| 0.1.x | No |

## Reporting

Do not disclose vulnerabilities in public issues. Use GitHub's private vulnerability reporting for `chagdhar/effectlint` when enabled. Otherwise contact the maintainer privately through the address listed on the GitHub profile.

Include:

- affected version and operating system;
- a minimal reproduction;
- impact and required preconditions;
- whether untrusted code, secrets, or network access were involved.

EffectLint's documented lack of kernel isolation is not itself a vulnerability. A report is useful when the implementation violates the guarantees stated in `docs/security-model.md`.
