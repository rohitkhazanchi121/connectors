# Pull Request

## Summary

Provide a concise description of the changes introduced by this pull request.

For **new connectors**, also include:
- Connector name
- Supported authentication method(s)
- Required configuration or environment variables
- Any known limitations or follow-up work

---

## Azure DevOps Work Item

Reference the associated Azure DevOps work item using the `AB#<TicketNumber>` format.

Example:
```
AB#12345
```

---

## Validation

Describe how these changes were validated.

Include, where applicable:
- Unit tests
- Integration tests
- Manual testing
- Links to deployed development environments or resources

---

## General Checklist

- [ ] Added a clear description of the change
- [ ] Verified the changes through appropriate testing
- [ ] Followed the project's coding standards and guidelines
- [ ] Ran `ruff check` and `ruff format --check`
- [ ] Linked the associated Azure DevOps work item (optional for hotfixes)
- [ ] Linked any dependent pull requests (if applicable)

---

## Connector Checklist (If Applicable)

### New Connector

- [ ] Added or updated connector documentation in `.connecthub/docs`
- [ ] Added the connector label to `.github/labeler.yml`
- [ ] Added unit tests
- [ ] Added integration tests (if applicable)
- [ ] Added or updated configuration examples
- [ ] Verified the connector follows existing `connecthub` architecture and conventions

### Existing Connector Changes

- [ ] Linked the associated GitHub Issue (or created one if none existed)
- [ ] Updated documentation to reflect any behavior or configuration changes
- [ ] Added or updated test coverage for the modified functionality
