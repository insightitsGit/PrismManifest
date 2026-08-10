# Contributing to PrismManifest

Thanks for helping improve a zero-trust tool-argument gate.

## Discussions vs issues

- **[Discussions](https://github.com/insightitsGit/PrismManifest/discussions)** — design questions, pilots, architecture, “how should I integrate?”
- **[Issues](https://github.com/insightitsGit/PrismManifest/issues)** — concrete bugs and actionable feature requests
- **Security** — see [SECURITY.md](SECURITY.md) (private report only)

## Development setup

```bash
git clone https://github.com/insightitsGit/PrismManifest.git
cd PrismManifest
python -m pip install -e ".[dev]"
python -m pytest -q
```

Optional CUDA / docs extras: `.[cuda]`, `.[docs]`.

## Pull requests

1. Keep changes focused; match existing module style.
2. Add or update tests for behavior changes.
3. Do not commit secrets, `.env`, `.keys`, customer PDFs, or live API keys.
4. Prefer honest docs — do not overclaim CUDA Graphs, dual-vendor OCR, or production SLA without evidence.

## Code of conduct

Be respectful. Harassment or abuse is not tolerated; maintainers may close threads or block accounts.
