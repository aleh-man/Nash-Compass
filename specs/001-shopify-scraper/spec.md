# Feature Specification: Shopify Privacy Policy Email Extractor

**Feature Branch**: `001-shopify-scraper`  
**Created**: February 26, 2026  
**Status**: Draft  
**Input**: User description: "Shopify App Store — Privacy Policy Email Extractor PRD v1.0"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Process a batch of URLs and extract emails (Priority: P1)

As a user, I want to run a CLI script against a text file containing a list of Shopify App Store URLs so that it visits each URL, finds the privacy policy, and extracts developer emails into a CSV file.

**Why this priority**: This is the core functionality. Without it, the script provides no value.

**Independent Test**: Can be fully tested by running `python scraper.py test_batch.txt` with a small batch of 5 varied URLs. It delivers a populated CSV with accurate email extraction.

**Acceptance Scenarios**:

1. **Given** a text file `batch_01.txt` with valid app URLs, **When** the script is run `python scraper.py batch_01.txt`, **Then** the script creates a file `results_batch_01.csv` and populates it with extracted data.
2. **Given** an app with a valid email in its privacy policy, **When** processed, **Then** the output row contains the app name, URL, privacy policy URL, the extracted email, and an `ok` status.
3. **Given** an app without a privacy policy link, **When** processed, **Then** the output row status is `no_privacy_link_found`.

---

### User Story 2 - Survive interruptions and resume batches (Priority: P1)

As a user, I want the script to save results incrementally and skip previously processed URLs if I restart the script on the same batch file, so that no progress is lost if my terminal crashes or I lose internet.

**Why this priority**: Essential for reliability. Crawling ~2,000 URLs is error-prone, and losing mid-batch progress is unacceptable.

**Independent Test**: Can be tested by force-quitting the script halfway through a batch and re-running the same command to observe that the output CSV is appended to, not overwritten, and completed URLs are skipped.

**Acceptance Scenarios**:

1. **Given** an existing `results_batch_01.csv` with 10 processed rows, **When** I run `python scraper.py batch_01.txt` again, **Then** those 10 URLs are skipped (read from the CSV) and processing resumes at the 11th URL.
2. **Given** the script is currently processing a URL, **When** the URL finishes, **Then** the script immediately flushes the new row to the CSV file on disk.

---

### User Story 3 - Configurable execution flags (Priority: P2)

As an advanced user, I want to adjust concurrency limits, delays, and HTTP timeouts via CLI flags, so that I can optimize the crawl speed without hitting Shopify rate limits.

**Why this priority**: Necessary for tuning performance, but default values (0.7s delay, 5 concurrency) provide a viable MVP experience.

**Independent Test**: Can be tested by running the script with `--delay 2.0 --concurrency 2` and observing the pacing in the live progress terminal output.

**Acceptance Scenarios**:

1. **Given** a batch of URLs, **When** I run the script with `--output custom.csv`, **Then** the results are written to `custom.csv` instead of the default.
2. **Given** a batch of URLs, **When** I run the script with `--delay 1.5`, **Then** requests to `apps.shopify.com` are spaced apart by exactly 1.5 seconds.

### Edge Cases

- What happens when a privacy policy URL is a PDF? → Skipped with status `pdf_skipped`.
- What happens when the privacy policy URL points to Google Docs or Notion? → Skipped with status `gdoc_or_notion_skipped`.
- What happens when the privacy policy URL returns a 403 Forbidden? → Logged as `policy_fetch_failed_403`.
- What happens when multiple privacy policy links exist? → The script uses the first one found that does NOT contain `shopify.com/legal`.
- What happens when the email uses obfuscation (e.g., `[at]`, `&#64;`)? → The obfuscation parser resolves these to `@` before matching the regex.
- What happens when the privacy policy is a Javascript SPA and requires rendering? → If final page body < 500 chars with no email matches, status `redirect_or_login_wall`.
- What happens when a 429 Too Many Requests is encountered? → The script respects the `Retry-After` header or applies exponential backoff (up to 3 retries).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST accept a single plain-text file containing Shopify App Store URLs.
- **FR-002**: System MUST fetch `apps.shopify.com` pages sequentially, with a default configurable delay of 0.7s between requests.
- **FR-003**: System MUST parse the Shopify App Page to locate the app developer's Privacy Policy URL.
- **FR-004**: System MUST fetch Privacy Policy pages concurrently (default max 5), but limit to 1 concurrent request per domain.
- **FR-005**: System MUST extract standard and obfuscated emails from the Privacy Policy page text, bypassing HTML structure.
- **FR-006**: System MUST filter out false positives (e.g., `.png@`, `example.com`, TLDs < 2 chars).
- **FR-007**: System MUST write results immediately to a CSV file (append mode + explicit `flush()`).
- **FR-008**: System MUST cache privacy policy URLs in-memory during a run to avoid fetching the exact same policy multiple times.
- **FR-009**: System MUST read the target output CSV file on startup to populate a `processed_urls` set for resuming failed batches.

### Key Entities

- **URL Batch**: A set of Shopify App Store URLs to be processed.
- **App Data**: Represents the extracted data per app (App Name, App URL, Policy URL, Emails, Status).
- **Policy Cache**: In-memory dictionary mapping Privacy Policy URLs to lists of discovered emails.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Email extraction rate ≥ 60% of processed URLs yield at least one valid email.
- **SC-002**: False positive rate < 5% non-email strings captured as emails.
- **SC-003**: Zero crashes mid-batch; all partial progress is preserved on disk instantly.
- **SC-004**: Processing speed allows ~2,000 URLs to be fully processed within 2-3 hours total.