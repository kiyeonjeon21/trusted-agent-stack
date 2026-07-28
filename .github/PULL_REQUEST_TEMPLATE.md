## Summary

<!-- What changed, and why? -->

## Trust and safety impact

<!-- Which trust boundary, verifier, repair path, tool, or receipt contract changes? -->

- [ ] No trust or safety behavior changes
- [ ] Trust or safety behavior changes are described above

## Validation

<!-- List automated tests, manual checks, and booth/UI validation. -->

```text
uv run ruff check .
uv run pytest
npm --prefix frontend run build
```

## Screenshots or receipts

<!-- Required for visible UI changes or receipt-contract changes. -->

## Checklist

- [ ] I read `CONTRIBUTING.md`.
- [ ] I added or updated tests for behavioral changes.
- [ ] Verification still fails closed.
- [ ] Repaired actions are revalidated before execution.
- [ ] No credentials, real banking details, private data, or `.env` files are included.
- [ ] Documentation reflects user-visible or operational changes.
