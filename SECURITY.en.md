# Security Policy

[Tiếng Việt](SECURITY.md) | **English**

## Supported versions

Security fixes are made on `main` and shipped in the next release. Only the
latest release receives fixes; upgrade to it before you report a problem found
in an older version.

| Version | Supported |
| :--- | :--- |
| Latest release | Yes |
| Earlier releases | No |
| `main` | Yes |

OpenDX-OS releases before 1.0.0 are development releases. Review the
[installation guide](https://nguyentin05.github.io/opendx-os/en/operations/installation/)
before you expose an installation to other people.

## Reporting a vulnerability

Do not report security vulnerabilities through public GitHub issues, pull
requests, or Discord.

Report them through
[GitHub private vulnerability reporting](https://github.com/nguyentin05/opendx-os/security/advisories/new).
Include as much of the following as you can:

- The affected component and version or commit
- Steps to reproduce, or a proof of concept
- The impact, for example on authorization, data isolation between departments
  or users, file quarantine, or audit integrity
- Any suggested fix or mitigation

## What to expect

- We acknowledge your report within 48 hours.
- We confirm whether the issue is a vulnerability and keep you informed while
  we work on a fix.
- We agree on a disclosure date with you, publish a security advisory when the
  fix is released, and credit you unless you prefer to remain anonymous.

Please give us reasonable time to release a fix before you disclose the issue
publicly.

## Security model

The security requirements and acceptance scenarios are defined in
[security and acceptance criteria](https://nguyentin05.github.io/opendx-os/en/reference/security/).
Each release states which scenarios it has verified; a requirement that is
documented is not a claim that it has been verified in every deployment.
