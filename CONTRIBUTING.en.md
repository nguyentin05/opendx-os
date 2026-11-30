# Contributing to OpenDX-OS

[Tiếng Việt](CONTRIBUTING.md) | **English**

Thank you for your interest in OpenDX-OS. This guide explains how to report
problems, propose changes, and get a pull request merged.

Everyone taking part in the project is expected to follow the
[code of conduct](CODE_OF_CONDUCT.en.md).

## Ways to contribute

- Report a bug or request a feature in
  [GitHub Issues](https://github.com/nguyentin05/opendx-os/issues), using the
  issue templates.
- Improve the documentation, including the Vietnamese translation.
- Fix a bug or implement a feature that has an open issue.
- Write a sample application package for a new business process.

Report security vulnerabilities privately, as described in the
[security policy](SECURITY.en.md). Do not open a public issue for them.

## Before you start

For anything larger than a small fix, open an issue or comment on an existing
one first, so the approach can be agreed before you write code. Changes to a
shared contract, such as the manifest schema, a data contract, or an API, need
this discussion, because they affect every application and capability.

Read the parts of the documentation that cover your change:

- [Architecture](https://nguyentin05.github.io/opendx-os/en/architecture/) and the
  [architecture decision records](https://nguyentin05.github.io/opendx-os/en/adr/)
- [Data contracts](https://nguyentin05.github.io/opendx-os/en/reference/data-contracts/)
- [Security and acceptance criteria](https://nguyentin05.github.io/opendx-os/en/reference/security/)
- [Adding an application](https://nguyentin05.github.io/opendx-os/en/guides/adding-an-app/)

A change that contradicts an accepted decision needs a new ADR that supersedes
it.

## Development setup

You need Docker with Docker Compose v2, Git, Go (the version in
`operator/go.mod`), Node.js with npm, and Python 3.12 with PyYAML. Start the
stack as described in the
[getting started guide](https://nguyentin05.github.io/opendx-os/en/get-started/).

Before you open a pull request, run the checks that cover your change:

```bash
make check                                  # hygiene and architecture checks
python3 -m unittest discover -s tests -v    # Python tests
make test                                   # Go tests, UI tests, and the UI build
```

The [verification guide](https://nguyentin05.github.io/opendx-os/en/contribute/verification/)
lists the checks for each module, including the stack tests that need a running
platform.

## Making changes

- Keep each pull request to one topic. Do not mix refactoring or formatting
  with a behavior change.
- Add or update tests for every behavior change.
- Keep business logic out of shared code: Tier 1 and Tier 2 code must not
  depend on a specific application. `make check-architecture` enforces this.
- Update the documentation and `.env.example` in the same pull request when
  you change behavior, configuration, or a command.

### Commit messages and pull request titles

Use [Conventional Commits](https://www.conventionalcommits.org/). Pull requests
are squash-merged, and the title becomes the commit message and the release
note entry:

```text
<type>(<scope>): <summary>
```

| Type | Use for |
| :--- | :--- |
| `feat` | A new feature |
| `fix` | A bug fix |
| `docs` | Documentation only |
| `refactor`, `test`, `perf` | Code changes that do not change behavior |
| `build`, `ci`, `chore` | Build, dependencies, and tooling |

The scope names the affected part, such as `operator`, `ui`, `ai`, `process`,
or `deploy`. Mark a breaking change with `!` after the scope, for example
`feat(operator)!: ...`, and describe the migration in the pull request.

## Pull requests

1. Fork the repository and create a branch from `main`.
2. Make your change and run the checks above.
3. Open a pull request and complete the template: what changed, why, how you
   verified it, and anything you did not verify.
4. All required CI checks must pass. A maintainer reviews the change and may
   ask for revisions.

## Documentation and translations

Project documentation is written in English, which is the source. A
Vietnamese translation of a page (`page.vi.md`) must not add requirements, and
the English page takes precedence when the two differ.

The community files at the repository root, `README`, `CONTRIBUTING`,
`CODE_OF_CONDUCT`, `SECURITY`, and `ROADMAP`, have two versions: `X.en.md` is
the English source and `X.md` is its Vietnamese translation, which GitHub shows
by default. Change both in the same pull request.

## License

OpenDX-OS is licensed under the [Apache License 2.0](LICENSE). By submitting a
contribution, you agree that it is licensed under the same terms, as described
in section 5 of the license. New source files carry an SPDX license header; see
[source hygiene](https://nguyentin05.github.io/opendx-os/en/contribute/source-hygiene/)
for the required headers and the rules for third-party code.
