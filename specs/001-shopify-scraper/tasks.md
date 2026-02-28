---
description: "Task list template for feature implementation"
---

# Tasks: Shopify Privacy Policy Email Extractor

**Input**: Design documents from `/specs/001-shopify-scraper/`
**Prerequisites**: plan.md (required), spec.md (required for user stories)

**Organization**: Tasks are grouped by logical phases mapped to user stories.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and basic structure

- [x] T001 Create `requirements.txt` with `httpx`, `beautifulsoup4`, `lxml`
- [x] T002 Create empty `scraper.py` and set up standard Python CLI boilerplate (`argparse`, `asyncio.run()`)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core infrastructure for asynchronous execution and HTTP clients

- [x] T003 Set up asynchronous `httpx.AsyncClient` with custom User-Agent, headers, timeouts, and redirect following limits.
- [x] T004 Implement an HTTP retry wrapper with exponential backoff for transient errors (429, 5xx) and connection timeouts.
- [x] T005 Create the standard standard email and obfuscated email Regex matching functions.

---

## Phase 3: User Story 1 - Process a batch of URLs and extract emails (Priority: P1) 🎯 MVP

**Goal**: Core sequential fetching of Shopify apps, parsing, external fetching, and basic CSV writing.

### Implementation for User Story 1

- [x] T006 [US1] Implement `fetch_shopify_page()` logic: strip query params, fetch HTML.
- [x] T007 [US1] Implement `extract_policy_url()` logic: parse `<h1>` for app name, find non-Shopify `privacy policy` `<a>` tag.
- [x] T008 [US1] Implement `fetch_privacy_policy()` logic: filter PDFs/GDocs, fetch external page, handle soft `redirect_or_login_wall` logic.
- [x] T009 [US1] Implement `extract_emails()`: clean HTML to text, de-obfuscate text, run regex, deduplicate, and validate against false positives.
- [x] T010 [US1] Implement the main processing loop: Read URLs from input batch file, execute sequence (T006->T009), output to CSV.

---

## Phase 4: User Story 2 - Survive interruptions and resume batches (Priority: P1)

**Goal**: Incremental disk persistence and memory caches for crash safety.

### Implementation for User Story 2

- [x] T011 [US2] Enhance CSV writing to open in append mode, write header if missing, and explicitly call `flush()` per row.
- [x] T012 [US2] Implement `processed_urls` initialization on script start by parsing existing CSV (if any) to skip completed apps.
- [x] T013 [US2] Add `policy_cache` dictionary to map unique privacy policy URLs to their found emails to prevent duplicate fetches in a single run.

---

## Phase 5: User Story 3 - Configurable execution flags (Priority: P2)

**Goal**: Concurrency limits and CLI flexibility.

### Implementation for User Story 3

- [x] T014 [US3] Implement `argparse` flags for `--output`, `--concurrency`, `--delay`, `--timeout`, and `--retries`.
- [x] T015 [US3] Implement sequential delay mechanism (e.g., `asyncio.sleep()`) between Shopify URL fetches based on `--delay`.
- [x] T016 [US3] Implement async worker pools or `asyncio.Semaphore` (max 5) for external policy fetches, and per-domain soft locking.
- [x] T017 [US3] Add live progress terminal outputs (e.g., `[47/150] ✓ App Name — 2 emails found`).

---

## Implementation Strategy

1. **Setup & Foundation**: Get `requirements.txt` and the basic async HTTP client working.
2. **MVP**: Build the pipeline strictly for one URL, then apply it in a loop.
3. **Resilience**: Add the immediate CSV `flush()`, load `processed_urls` on start, and add the domain cache.
4. **Scale Control**: Wrap the external requests in semaphores and add delays between the Shopify requests. Update CLI arguments.
