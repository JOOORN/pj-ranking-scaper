import asyncio
import aiohttp
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, parse_qs, urlencode
import random
from datetime import datetime
import sys

# Configuration
if len(sys.argv) < 2:
    print('Usage: python scaper.py <baseURL>', file=sys.stderr)
    print('Example: python scaper.py "https://www.pj-ranking.de/review/read/?fachrichtung=0&uni_city=0&country=DE&city=268&hospital=0"', file=sys.stderr)
    sys.exit(1)

BASE_URL = sys.argv[1]
DELAY_MS = 1000
JITTER_MS = 200
CONCURRENCY = 4
RETRY_ATTEMPTS = 3
RETRY_BASE_MS = 1000
MAX_PAGES = 200
MAX_CONSECUTIVE_NO_NEW = 2

counter = 0


def jittered_delay():
    """Calculate delay with jitter in seconds."""
    jitter = random.randint(-JITTER_MS, JITTER_MS)
    return max(0, DELAY_MS + jitter) / 1000.0


async def fetch_with_retries(session, url, attempts=RETRY_ATTEMPTS, base_delay=RETRY_BASE_MS):
    """Fetch URL with exponential backoff retry logic."""
    last_err = None
    
    for i in range(attempts):
        try:
            async with session.get(url) as response:
                response.raise_for_status()
                return await response.text()
        except aiohttp.ClientError as err:
            last_err = err
            status = err.status if hasattr(err, 'status') else None
            retryable = status is None or (500 <= status < 600)
            
            if not retryable:
                break
            
            wait = (base_delay / 1000.0) * (2 ** i) + random.random() * 0.2
            await asyncio.sleep(wait)
    
    raise last_err


async def fetch_studientage(session, url):
    """Fetch Studientage value from review page."""
    try:
        html = await fetch_with_retries(session, url)
        soup = BeautifulSoup(html, 'html.parser')
        
        # Find the dt element containing 'Studientage'
        studientage_dt = None
        for dt in soup.find_all('dt'):
            text = dt.get_text().strip().replace(':', '').lower()
            if text == 'studientage':
                studientage_dt = dt
                break
        
        if studientage_dt:
            dd = studientage_dt.find_next_sibling('dd')
            if dd:
                return dd.get_text().strip()
        
        return 'Studientage not found'
    
    except Exception as e:
        print(f'Error fetching Studientage: {e}', file=sys.stderr)
        return 'Error'


def parse_start_timestamp(date_str):
    """Parse date range string and return timestamp of start date."""
    if not date_str or not isinstance(date_str, str):
        return 0
    
    # Split by dash and take first part
    parts = [p.strip() for p in date_str.split('-')]
    if not parts:
        return 0
    
    start = parts[0]
    
    # Match MM/YY or M/YY format
    import re
    match = re.match(r'(\d{1,2})/(\d{2,4})', start)
    if not match:
        return 0
    
    month = int(match.group(1))
    year = int(match.group(2))
    
    if year < 100:
        year += 2000
    
    if month < 1 or month > 12:
        month = 1
    
    try:
        return datetime(year, month, 1).timestamp()
    except ValueError:
        return 0


async def add_studientage_to_table():
    """Main function to scrape and process all pages."""
    global counter
    
    async with aiohttp.ClientSession() as session:
        try:
            # Fetch first page
            parsed_url = urlparse(BASE_URL)
            first_html = await fetch_with_retries(session, BASE_URL)
            
            seen_hrefs = set()
            consecutive_no_new = 0
            results = []
            
            current_page = 1
            
            while current_page <= MAX_PAGES:
                # Build page URL
                if current_page == 1:
                    html = first_html
                else:
                    # Add delay before fetching next page
                    await asyncio.sleep(jittered_delay())
                    
                    # Parse query params and update page number
                    params = parse_qs(parsed_url.query)
                    params['page'] = [str(current_page)]
                    
                    page_url = f"{parsed_url.scheme}://{parsed_url.netloc}{parsed_url.path}?{urlencode(params, doseq=True)}"
                    html = await fetch_with_retries(session, page_url)
                
                soup = BeautifulSoup(html, 'html.parser')
                
                # Find table rows
                table = soup.find('table', id='review_list')
                if not table:
                    break
                
                rows = table.find_all('tr')
                
                # Collect entries with hrefs
                entries = []
                for row in rows:
                    city_td = row.find('td', class_='city')
                    fach_td = row.find('td', class_='fachrichtung')
                    inst_td = row.find('td', class_='hospital')
                    date_td = row.find('td', class_='date')
                    note_td = row.find('td', class_='avg_good')
                    link = row.find('a')
                    
                    if link and link.get('href'):
                        city = city_td.get_text().strip() if city_td else ''
                        fachrichtung = fach_td.get_text().strip() if fach_td else ''
                        institution = inst_td.get_text().strip() if inst_td else ''
                        date = date_td.get_text().strip() if date_td else ''
                        note = note_td.get_text().strip() if note_td else ''
                        href = link.get('href').strip()
                        
                        entries.append({
                            'city': city,
                            'fachrichtung': fachrichtung,
                            'institution': institution,
                            'date': date,
                            'note': note,
                            'href': href
                        })
                
                # Break if no entries found
                if not entries:
                    break
                
                # Filter new entries
                new_entries = [e for e in entries if e['href'] not in seen_hrefs]
                
                if not new_entries:
                    consecutive_no_new += 1
                    if consecutive_no_new >= MAX_CONSECUTIVE_NO_NEW:
                        break
                    current_page += 1
                    continue
                
                # Reset counter and mark as seen
                consecutive_no_new = 0
                for e in new_entries:
                    seen_hrefs.add(e['href'])
                
                # Process entries with concurrency control
                semaphore = asyncio.Semaphore(CONCURRENCY)
                
                async def process_entry(entry):
                    global counter
                    async with semaphore:
                        await asyncio.sleep(jittered_delay())
                        full_url = urljoin('https://www.pj-ranking.de', entry['href'])
                        studientage = await fetch_studientage(session, full_url)
                        
                        # print(f"Stadt: {entry['city']}")
                        # print(f"Fachrichtung: {entry['fachrichtung']}")
                        # print(f"Institution: {entry['institution']}")
                        # print(f"Date: {entry['date']}")
                        # print(f"Note: {entry['note']}")
                        # print(f"Studientage: {studientage}")
                        # print('----------------------------------------')
                        print(f"Processed entry: {entry['city']} | {entry['institution']} | {entry['fachrichtung']} | Studientage: {studientage}")
                        
                        counter += 1
                        
                        return {
                            'city': entry['city'],
                            'institution': entry['institution'],
                            'fachrichtung': entry['fachrichtung'],
                            'date': entry['date'],
                            'studientage': studientage
                        }
                
                # Process all entries
                tasks = [process_entry(e) for e in new_entries]
                batch_results = await asyncio.gather(*tasks)
                results.extend(batch_results)
                
                current_page += 1
            
            # Sort results
            def sort_key(item):
                city = (item.get('city') or '').strip().lower()
                institution = (item.get('institution') or '').strip().lower()
                fachrichtung = (item.get('fachrichtung') or '').strip().lower()
                timestamp = parse_start_timestamp(item.get('date', ''))
                
                return (city, institution, fachrichtung, -timestamp)
            
            results.sort(key=sort_key)
            
            # Print summary
            print('\nSummary (all entries sorted by start date desc):')
            if not results:
                print('No entries found.')
            else:
                for r in results:
                    print(f"Stadt: {r['city']} | Institution: {r['institution']} | "
                          f"Fachrichtung: {r['fachrichtung']} | Date: {r.get('date', '')} | "
                          f"Studientage: {r['studientage']}")
            
            return counter
        
        except Exception as e:
            print(f'Error fetching the main table page: {e}', file=sys.stderr)
            return counter


async def main():
    """Entry point."""
    total = await add_studientage_to_table()
    print(f'\nTotal entries processed: {total}')


if __name__ == '__main__':
    asyncio.run(main())