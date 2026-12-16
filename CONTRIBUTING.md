# Contributing to tubeseek

Thanks for taking the time to contribute! Issues and pull requests are welcome.

## Development setup

```bash
git clone https://github.com/shamikalk/tubeseek
cd tubeseek
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
```

## Running the tests

The test suite is fully offline — it uses `httpx.MockTransport` with realistic
YouTube response fixtures, so no network access is needed:

```bash
python -m pytest
```

Optional style check (ruff is configured in `pyproject.toml`):

```bash
ruff check .
```

When changing parsing logic, please also run a quick live check against YouTube to
confirm the current response shape, e.g.:

```python
from tubeseek import TubeSeek

yt = TubeSeek(language="en", region="US")
print(yt.search("lofi", limit=3).videos)
print(yt.video("QHGrpDSp-1Y"))
```

Live tests are not part of CI because YouTube's responses change over time.

## Project layout

```
src/tubeseek/
  __init__.py     public exports
  client.py       TubeSeek (synchronous)
  aio.py          AsyncTubeSeek (asynchronous)
  _dataapi.py     YouTube Data API v3 backend
  filters.py      search filter validation + protobuf encoding
  parsing.py      pure functions that turn YouTube JSON into models
  models.py       dataclasses, Page, SearchResults and async page variants
  errors.py       exception hierarchy
  utils.py        id extraction, count / duration / date parsing
tests/
  conftest.py     FakeYouTube (httpx.MockTransport) + response fixtures
  test_*.py       unit tests
```

## Guidelines

- **Keep it dependency-free** beyond `httpx`.
- **Parsing functions stay pure** — `parsing.py` takes JSON dicts and returns
  models; add a fixture in `tests/conftest.py` and a test in `tests/test_parsing.py`
  when YouTube changes a response shape.
- **Sync and async stay in step** — a new method on `TubeSeek` should have an
  equivalent on `AsyncTubeSeek`, with matching arguments and docs.
- **Python 3.9 compatible** — use `from __future__ import annotations` and
  `typing.List` / `Optional` / `Dict` in runtime-evaluated positions.
- **Be polite to YouTube** — no scraping loops, no bypassing logins or rate
  limits.
- Add a line to `CHANGELOG.md` under an `Unreleased` heading for user-facing
  changes.

## Reporting bugs

Please include:

- the tubeseek version (`python -c "import tubeseek; print(tubeseek.__version__)"`),
- Python version and OS,
- the code that failed and the full traceback,
- the query / video id used (if it is a parsing problem).

**Security / Terms of Service:** do not open public issues containing API keys.
