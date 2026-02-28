# Implementation Plan: Shopify Privacy Policy Email Extractor

**Branch**: `001-shopify-scraper` | **Date**: February 26, 2026 | **Spec**: specs/001-shopify-scraper/spec.md
**Input**: Feature specification from `specs/001-shopify-scraper/spec.md`

## Summary

A lightweight, single-file Python CLI script (`scraper.py`) to sequentially scrape Shopify App Store pages for their privacy policy links, concurrently fetch those policies while respecting domain limits, extract standard and obfuscated emails, and instantly write resilient, resumable progress to a CSV file.

## Technical Context

**Language/Version**: Python 3.10+
**Primary Dependencies**: `httpx`, `beautifulsoup4`, `lxml`
**Storage**: Local CSV files (incremental append with flush)
**Testing**: Manual testing via batches as specified in PRD
**Target Platform**: macOS (local execution)
**Project Type**: CLI Script (single file)
**Performance Goals**: ~1.4 requests/sec to Shopify, fast asynchronous external crawling up to 5 concurrent reqs.
**Constraints**: Single machine execution, no database, strictly pure HTTP requests (no browsers/Selenium/AI).
**Scale/Scope**: ~2,000 URLs broken into 100-150 line batch files.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- [x] Conforms to PRD rules (no headless browser, no AI, no APIs).
- [x] Employs proper rate-limiting.

## Project Structure

### Documentation (this feature)

```text
specs/001-shopify-scraper/
├── plan.md              
├── spec.md              
└── tasks.md             
```

### Source Code (repository root)

```text
# Single project script structure
/
├── scraper.py
└── requirements.txt
```

**Structure Decision**: A single-file implementation (`scraper.py`) and a `requirements.txt` file as specified in the PRD's technical architecture section.
