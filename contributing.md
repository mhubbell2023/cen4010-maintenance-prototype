
# Contributing to WorkOrder Hub

Thank you for your interest in contributing to WorkOrder Hub. Contributions that improve functionality, reliability, usability, and documentation are welcome.

## Getting Started

1. Fork the repository.
2. Clone your fork to your local development environment.
3. Follow the installation and configuration instructions in [README.md](README.md).
4. Create a dedicated branch for your proposed changes.
5. Verify that the existing automated tests pass before making changes.

## Development Guidelines

- Follow the existing layered architecture and maintain separation of concerns.
- Write readable, maintainable Python code consistent with PEP 8 guidelines.
- Keep changes focused on a specific feature, improvement, or bug fix.
- Maintain compatibility with existing application functionality.
- Update documentation when introducing changes to application behavior.
- Avoid unnecessary dependencies and architectural complexity.

## Testing Requirements

All contributions should be validated before submission.

- Run the complete automated test suite.
- Add tests for new functionality and bug fixes where applicable.
- Verify affected user workflows through manual testing.
- Ensure existing functionality remains operational.

Execute the automated test suite using:

```powershell
python -m unittest discover -s tests -v
```

## AI-Assisted Development

AI-assisted development is permitted, but contributors remain responsible for the correctness, security, and maintainability of their contributions.

- Review and understand AI-generated code before incorporating it.
- Validate generated implementations through appropriate testing.
- Preserve human oversight of AI-generated maintenance recommendations.
- Maintain core application functionality when AI services are unavailable.
- Avoid exposing sensitive resident information to external AI services.

## Security and Privacy

- Never commit API keys, passwords, secret keys, or sensitive configuration.
- Do not include actual resident information, maintenance records, or private photographs in repository contributions.
- Preserve existing authentication, access control, and input validation mechanisms.
- Use synthetic data when developing and testing application functionality.

## Reporting Issues

When reporting a bug or suggesting an improvement, include:

- A clear description of the issue or proposed improvement.
- Steps to reproduce the issue, if applicable.
- Expected and observed behavior.
- Relevant environment details.
- Screenshots or error messages when helpful.

Remove sensitive information before submitting an issue.

## Submitting Changes

1. Create a descriptive feature or bug-fix branch.
2. Implement and validate your changes.
3. Commit changes using clear, descriptive commit messages.
4. Push your branch to your fork.
5. Open a pull request describing the changes, their purpose, and the validation performed.

Contributions should remain consistent with the project's primary objective of improving residential maintenance coordination.

## License

By contributing to WorkOrder Hub, you agree that your contributions will be licensed under the project's [MIT License](LICENSE).