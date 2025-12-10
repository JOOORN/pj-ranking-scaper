# Description
This is a scraper for pj-ranking.de, which allows to summarize all entries there are for one specific city.
The main focus for this project was to find out, which facilites offer Studientage. Therefore we look at all entries without filtering, to see whether that might have changed over time.

# Usage
```
python3 scraper.py <base-url>
```
The base-url you can simply copy after selecting a specific city.

For example for Mainz it would be: https://www.pj-ranking.de/review/read/?fachrichtung=0&uni_city=0&country=DE&city=268&hospital=0

Therefore:
```
python3 scraper.py https://www.pj-ranking.de/review/read/?fachrichtung=0&uni_city=0&country=DE&city=268&hospital=0
```

# Result
![scraper result](./result.png?raw=true "scraper result")

# How to install
- Download this repo as a zip or clone it using git
- Install python from the official Website: https://www.python.org/downloads/
- Install requirements:
```
pip install aiohttp beautifulsoup4
```
