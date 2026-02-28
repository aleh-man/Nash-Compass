import argparse
import asyncio
import csv
import logging
import os
import re
from typing import List, Optional, Set, Dict, Tuple
from urllib.parse import urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup

# Configure logging (for terminal progress and basic errors, could also be printed directly)
# Based on PRD we just need a single line of progress per URL
# But logging is useful for warnings

# --- Constants & Configuration ---
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
}

# Standard email regex from PRD
STANDARD_EMAIL_REGEX = re.compile(r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}')

# Obfuscation patterns
OBFUSCATION_AT_PATTERNS = [
    r'\[at\]', r'\(at\)', r'\{at\}', r'\bat\b', r'_at_', r'\bAT\b',
    r'&#64;', r'&#x40;'
]
OBFUSCATION_DOT_PATTERNS = [
    r'\[dot\]', r'\(dot\)', r'\{dot\}', r'\bdot\b', r'_dot_',
    r'&#46;'
]

# False positive domains
FALSE_POSITIVES = {
    "example.com", "sentry.io", "wixpress.com", "schema.org", "w3.org",
    "cloudflare.com", "googleapis.com"
}
FALSE_POSITIVE_PATTERNS = [
    re.compile(r'\.png@', re.IGNORECASE),
    re.compile(r'\.jpg@', re.IGNORECASE),
]

# --- Global State ---
# Policy Cache: dict[url] -> list[emails]
policy_cache: Dict[str, List[str]] = {}

# Processed URLs: set[url]
processed_urls: Set[str] = set()

# Domain-level semaphores for privacy policies
domain_semaphores: Dict[str, asyncio.Semaphore] = {}
domain_locks_lock = asyncio.Lock()


async def get_domain_semaphore(domain: str) -> asyncio.Semaphore:
    async with domain_locks_lock:
        if domain not in domain_semaphores:
            domain_semaphores[domain] = asyncio.Semaphore(1)
        return domain_semaphores[domain]

# --- Helper Functions ---

def clean_shopify_url(url: str) -> str:
    """Normalize the URL by stripping query parameters."""
    parsed = urlparse(url)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, '', '', ''))

def deobfuscate_text(text: str) -> str:
    """Replace obfuscated email patterns with standard characters."""
    for pattern in OBFUSCATION_AT_PATTERNS:
        text = re.sub(pattern, '@', text, flags=re.IGNORECASE)
    for pattern in OBFUSCATION_DOT_PATTERNS:
        text = re.sub(pattern, '.', text, flags=re.IGNORECASE)
    return text

def is_valid_email(email: str) -> bool:
    """Validate extracted email against rules."""
    email = email.lower()
    
    # Has a TLD shorter than 2 characters
    if len(email.split('.')[-1]) < 2:
        return False
        
    # Contains consecutive dots (..)
    if '..' in email:
        return False
        
    local_part = email.split('@')[0]
    # Starts or ends with a dot or hyphen in the local part
    if (local_part.startswith('.') or local_part.endswith('.') or 
       local_part.startswith('-') or local_part.endswith('-')):
        return False
        
    # Known false positive domains
    domain = email.split('@')[1] if '@' in email else ""
    if domain in FALSE_POSITIVES:
        return False
        
    # Known false positive patterns
    for pattern in FALSE_POSITIVE_PATTERNS:
        if pattern.search(email):
            return False
            
    return True

def extract_emails_from_text(html_content: str) -> List[str]:
    """Extract standard and obfuscated emails from HTML content."""
    soup = BeautifulSoup(html_content, 'lxml')
    plain_text = soup.get_text(separator=' ')
    
    # 1. Standard search
    found_emails = set(STANDARD_EMAIL_REGEX.findall(plain_text))
    
    # 2. Deobfuscate and search again
    deobfuscated_text = deobfuscate_text(plain_text)
    obfuscated_found = set(STANDARD_EMAIL_REGEX.findall(deobfuscated_text))
    found_emails.update(obfuscated_found)
    
    # 3. Check for mailto: links in raw HTML
    for a_tag in soup.find_all('a', href=True):
        href = a_tag['href']
        if href.lower().startswith('mailto:'):
            emails = href[7:].split('?')[0].split(',') # handle ?subject=... and multiple
            for e in emails:
                e = e.strip()
                if e:
                    found_emails.add(e)
    
    # Deduplicate and validate
    valid_emails = []
    for email in found_emails:
        email = email.lower().strip()
        if is_valid_email(email):
            valid_emails.append(email)
            
    return sorted(list(set(valid_emails)))

# --- Async HTTP Logic ---

async def fetch_with_retry(client: httpx.AsyncClient, url: str, max_retries: int) -> Tuple[Optional[httpx.Response], str]:
    """Fetch a URL with exponential backoff on transient errors."""
    delay = 2.0
    for attempt in range(max_retries + 1):
        try:
            response = await client.get(url)
            
            if response.status_code == 200:
                return response, "ok"
                
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    wait_time = int(retry_after)
                else:
                    wait_time = delay
                
                if attempt < max_retries:
                    await asyncio.sleep(wait_time)
                    delay *= 2
                    continue
                return response, "fetch_failed_429"
                
            if response.status_code == 403:
                return response, "fetch_failed_403"
                
            if response.status_code in (500, 502, 503, 504):
                if attempt < max_retries:
                    await asyncio.sleep(delay)
                    delay *= 2
                    continue
                return response, f"fetch_failed_{response.status_code}"
                
            return response, f"fetch_failed_{response.status_code}"
            
        except httpx.TimeoutException:
            if attempt == 0: # Retry once for timeouts per PRD
                await asyncio.sleep(3.0)
                continue
            return None, "timeout"
        except (httpx.ConnectError, httpx.ReadError, httpx.WriteError, httpx.PoolTimeout) as e:
            if "reset" in str(e).lower() and attempt == 0:
                continue
            return None, "connection_error"
        except Exception as e:
            return None, "connection_error"
            
    return None, "max_retries_exceeded"

# --- Main Logic ---

async def fetch_policy_task(client: httpx.AsyncClient, app_name: str, app_url: str, privacy_policy_url: str, global_concurrency: asyncio.Semaphore, args) -> Tuple[str, str, str, str, str]:
    """Fetch privacy policy page and extract emails."""
    all_emails_found = ""
    
    # URL type check
    if privacy_policy_url.lower().endswith('.pdf'):
        return app_name, app_url, privacy_policy_url, all_emails_found, "pdf_skipped"
        
    parsed_policy_url = urlparse(privacy_policy_url)
    domain = parsed_policy_url.netloc.lower()
    
    if 'docs.google.com' in domain or 'notion.so' in domain or 'notion.site' in domain:
        return app_name, app_url, privacy_policy_url, all_emails_found, "gdoc_or_notion_skipped"
        
    # Cache Check
    if privacy_policy_url in policy_cache:
        cached_emails = policy_cache[privacy_policy_url]
        if cached_emails:
            return app_name, app_url, privacy_policy_url, "; ".join(cached_emails), "ok_cached"
        else:
            return app_name, app_url, privacy_policy_url, "", "no_email_found"
            
    # Fetch with concurrency limits
    async with global_concurrency:
        domain_sem = await get_domain_semaphore(domain)
        async with domain_sem:
            policy_resp, policy_status_msg = await fetch_with_retry(client, privacy_policy_url, args.retries)
            
    if not policy_resp or policy_status_msg != "ok":
        if policy_status_msg == "timeout":
             return app_name, app_url, privacy_policy_url, all_emails_found, "policy_timeout"
        if policy_status_msg == "connection_error":
             return app_name, app_url, privacy_policy_url, all_emails_found, "policy_connection_error"
        return app_name, app_url, privacy_policy_url, all_emails_found, f"policy_{policy_status_msg}"
        
    # Validation
    # Truncate to 1MB
    policy_html = policy_resp.text[:1000000]
    
    # 4. Extract Emails
    emails = extract_emails_from_text(policy_html)
    policy_cache[privacy_policy_url] = emails
    
    if not emails:
        # Check for redirect/login wall
        if len(policy_html) < 500:
             return app_name, app_url, privacy_policy_url, "", "redirect_or_login_wall"
        return app_name, app_url, privacy_policy_url, "", "no_email_found"
        
    all_emails_found = "; ".join(emails)
    return app_name, app_url, privacy_policy_url, all_emails_found, "ok"

# --- Main Logic ---

async def main():
    parser = argparse.ArgumentParser(description="Shopify App Store Privacy Policy Email Extractor")
    parser.add_argument("input_file", help="Text file with one Shopify App URL per line")
    parser.add_argument("--output", help="Output CSV path (default: results_<input_filename>.csv)")
    parser.add_argument("--concurrency", type=int, default=5, help="Max concurrent requests to external domains")
    parser.add_argument("--delay", type=float, default=0.7, help="Seconds between requests to apps.shopify.com")
    parser.add_argument("--timeout", type=float, default=15.0, help="HTTP request timeout in seconds")
    parser.add_argument("--retries", type=int, default=3, help="Max retries on transient errors")
    
    args = parser.parse_args()
    
    input_file = args.input_file
    if not os.path.exists(input_file):
        print(f"Error: Input file '{input_file}' not found.")
        return
        
    output_file = args.output
    if not output_file:
        base_name = os.path.basename(input_file)
        name, _ = os.path.splitext(base_name)
        output_file = f"results_{name}.csv"
        
    # Read existing CSV to populate processed_urls
    if os.path.exists(output_file):
        try:
            with open(output_file, 'r', encoding='utf-8') as f:
                reader = csv.reader(f)
                headers = next(reader, None)
                if headers:
                    # Assuming app_url is the second column
                    for row in reader:
                        if len(row) > 1:
                            processed_urls.add(row[1])
            print(f"Resuming: found {len(processed_urls)} already processed URLs in {output_file}.")
        except Exception as e:
            print(f"Warning: Could not read existing output file for resuming ({e})")
            
    # Open CSV for append
    file_exists = os.path.exists(output_file)
    csv_file = open(output_file, 'a', encoding='utf-8', newline='')
    writer = csv.writer(csv_file)
    
    if not file_exists:
        writer.writerow(['app_name', 'app_url', 'privacy_policy_url', 'all_emails_found', 'status'])
        csv_file.flush()
        
    # Read URLs
    with open(input_file, 'r', encoding='utf-8') as f:
        urls = [line.strip() for line in f if line.strip()]
        
    total_urls = len(urls)
    
    # HTTP Client
    limits = httpx.Limits(max_connections=20, max_keepalive_connections=10)
    timeout = httpx.Timeout(args.timeout)
    
    global_concurrency = asyncio.Semaphore(args.concurrency)
    
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True, max_redirects=5, timeout=timeout, limits=limits) as client:
        print(f"Starting processing of {total_urls} URLs. DO NOT open the CSV file in Excel/Numbers while running.")
        
        batch_size = 15
        policy_tasks = []
        task_info = [] # Store tuple of (index, raw_url) to know order
        
        async def process_policy_batch(tasks_to_run, info_list):
            results = await asyncio.gather(*tasks_to_run)
            for (idx, raw_url), result in zip(info_list, results):
                app_name, app_url, policy_url, emails, status = result
                writer.writerow([app_name, app_url, policy_url, emails, status])
                csv_file.flush()
                processed_urls.add(app_url)
                
                # Terminal output
                mark = "✓" if status.startswith("ok") else "✗"
                emails_count = len(emails.split(';')) if emails else 0
                email_str = f"{emails_count} emails found" if status.startswith("ok") else status
                if status == "ok_cached":
                    email_str += " (cached policy)"
                print(f"[{idx}/{total_urls}] {mark} {app_name} — {email_str}")
        
        for index, raw_url in enumerate(urls, 1):
            app_url = clean_shopify_url(raw_url)
            if app_url in processed_urls:
                continue
                
            app_name = "Unknown App"
            privacy_policy_url = ""
            status = "pending"
            
            # 1. Fetch Shopify App Page
            response, status_msg = await fetch_with_retry(client, app_url, args.retries)
            
            if not response or status_msg != "ok":
                if status_msg == "timeout":
                    status = "shopify_timeout"
                elif status_msg == "connection_error":
                    status = "shopify_fetch_failed_connection_error"
                else:
                    status = f"shopify_{status_msg}"
                
                # Write failure immediately
                writer.writerow([app_name, app_url, privacy_policy_url, "", status])
                csv_file.flush()
                processed_urls.add(app_url)
                print(f"[{index}/{total_urls}] ✗ {app_url} — {status}")
                await asyncio.sleep(args.delay)
                continue
                
            html_content = response.text
            soup = BeautifulSoup(html_content, 'lxml')
            
            # Extract App Name
            h1_tag = soup.find('h1')
            if h1_tag:
                app_name = h1_tag.get_text(strip=True)
            else:
                title_tag = soup.find('title')
                if title_tag:
                    app_name = title_tag.get_text(strip=True).split(' - ')[0]
                    
            # 2. Extract Privacy Policy URL
            candidate_links = soup.find_all('a', string=re.compile(r'privacy\s*(policy|notice)?', re.IGNORECASE))
            
            for link in candidate_links:
                href = link.get('href')
                if href and 'shopify.com/legal' not in href:
                    privacy_policy_url = urljoin(str(response.url), href)
                    break
                    
            if not privacy_policy_url:
                if candidate_links:
                    status = "no_app_privacy_link"
                else:
                    status = "no_privacy_link_found"
                
                writer.writerow([app_name, app_url, privacy_policy_url, "", status])
                csv_file.flush()
                processed_urls.add(app_url)
                print(f"[{index}/{total_urls}] ✗ {app_name} — {status}")
                await asyncio.sleep(args.delay)
                continue
                
            # Queue policy fetch
            task = fetch_policy_task(client, app_name, app_url, privacy_policy_url, global_concurrency, args)
            policy_tasks.append(task)
            task_info.append((index, raw_url))
            
            # Process batch if full
            if len(policy_tasks) >= batch_size:
                await process_policy_batch(policy_tasks, task_info)
                policy_tasks = []
                task_info = []
                
            # Delay before next Shopify fetch
            await asyncio.sleep(args.delay)
            
        # Process remaining tasks
        if policy_tasks:
            await process_policy_batch(policy_tasks, task_info)

if __name__ == "__main__":
    asyncio.run(main())