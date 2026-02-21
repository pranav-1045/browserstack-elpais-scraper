import os
import threading
import time
import requests
import re
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.firefox.options import Options as FirefoxOptions
from selenium.webdriver.safari.options import Options as SafariOptions

# Load environment variables
load_dotenv()

TRANSLATE_API_KEY = os.getenv("TRANSLATE_API_KEY")
BS_USERNAME = os.getenv("BROWSERSTACK_USERNAME")
BS_ACCESS_KEY = os.getenv("BROWSERSTACK_ACCESS_KEY")

api_lock = threading.Lock()

def scrape_elpais_opinion(driver):
    print(f"[{driver.capabilities.get('browserName', 'Local')}] Starting scraping process...")
    driver.get("https://elpais.com/opinion/")
    time.sleep(3) 
    
    try:
        cookie_btn = driver.find_element(By.ID, "didomi-notice-agree-button")
        cookie_btn.click()
        time.sleep(1)
    except:
        pass 

    article_elements = driver.find_elements(By.CSS_SELECTOR, "article header h2 a")[:5]
    article_urls = [elem.get_attribute("href") for elem in article_elements]
    
    scraped_titles = []
    
    for i, url in enumerate(article_urls):
        driver.get(url)
        time.sleep(2)
        
        title = driver.find_element(By.CSS_SELECTOR, "h1").text
        scraped_titles.append(title)
        
        paragraphs = driver.find_elements(By.CSS_SELECTOR, "div[data-dtm-region='articulo_cuerpo'] p")
        content = "\n".join([p.text for p in paragraphs])
        
        print(f"\n--- Article {i+1} ---")
        print(f"Title: {title}")
        print(f"Content snippet: {content[:100]}...")
        
        try:
            img_element = driver.find_element(By.CSS_SELECTOR, "article img")
            img_url = img_element.get_attribute("src")
            img_data = requests.get(img_url).content
            
            with open(f"article_{i+1}_cover.jpg", "wb") as handler:
                handler.write(img_data)
        except Exception:
            pass
            
    return scraped_titles

def translate_titles(spanish_titles):
    print("\nStarting Translation...")
    english_titles = []
    url = "https://rapid-translate-multi-traduction.p.rapidapi.com/t"
    headers = {
        "content-type": "application/json",
        "X-RapidAPI-Key": TRANSLATE_API_KEY,
        "X-RapidAPI-Host": "rapid-translate-multi-traduction.p.rapidapi.com"
    }
    
    for title in spanish_titles:
        payload = {"from": "es", "to": "en", "q": title}
        try:
            # The lock forces the 5 parallel threads to wait in line here
            with api_lock:
                time.sleep(1) # Wait 1 second between requests
                response = requests.post(url, json=payload, headers=headers)
                response_data = response.json()
            
            # Catch API blocking errors gracefully
            if isinstance(response_data, dict) and "message" in response_data:
                print(f"RAPIDAPI ERROR: {response_data['message']}")
                break
                
            translated_text = response_data[0] 
            english_titles.append(translated_text)
        except Exception as e:
            print(f"Translation failed for '{title}'. Error: {e}")
            
    return english_titles

def analyze_headers(english_titles):
    print("\n--- Analyzing Headers ---")
    combined_text = " ".join(english_titles).lower()
    words = re.findall(r'\b\w+\b', combined_text)
    word_counts = Counter(words)
    
    repeated_words = {word: count for word, count in word_counts.items() if count > 2}
    
    if repeated_words:
        for word, count in repeated_words.items():
            print(f"'{word}': {count} times")
    else:
        print("No words were repeated more than twice.")

def run_assessment(driver):
    try:
        spanish_titles = scrape_elpais_opinion(driver)
        if spanish_titles:
            english_titles = translate_titles(spanish_titles)
            analyze_headers(english_titles)
    finally:
        driver.quit()

def run_local():
    print("Running locally on Chrome...")
    options = ChromeOptions()
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    run_assessment(driver)

def run_browserstack_thread(env_config):
    # This is the modern Selenium 4 fix for BrowserStack authentication
    bstack_options = {
        "os": env_config.get("os", ""),
        "osVersion": env_config.get("osVersion", ""),
        "browserName": env_config.get("browserName", ""),
        "sessionName": env_config.get("sessionName", ""),
        "userName": BS_USERNAME,       # Injecting username here
        "accessKey": BS_ACCESS_KEY     # Injecting access key here
    }
    
    if "deviceName" in env_config:
        bstack_options["deviceName"] = env_config["deviceName"]

    bstack_url = "https://hub-cloud.browserstack.com/wd/hub" # Clean URL
    
    browser_name = bstack_options.get("browserName", "").lower()
    if browser_name == "firefox":
        options = FirefoxOptions()
    elif browser_name == "safari":
        options = SafariOptions()
    else:
        options = ChromeOptions()
        
    options.set_capability('bstack:options', bstack_options)
    
    try:
        driver = webdriver.Remote(command_executor=bstack_url, options=options)
        run_assessment(driver)
    except Exception as e:
        print(f"Failed to connect to BrowserStack for {bstack_options.get('sessionName')}: {e}")

def run_browserstack_parallel():
    print("Starting parallel execution on BrowserStack...")
    if not BS_USERNAME or not BS_ACCESS_KEY:
        print("FATAL ERROR: Credentials not loading from .env file!")
        return

    environments = [
        {"os": "Windows", "osVersion": "11", "browserName": "Chrome", "sessionName": "Win11_Chrome"},
        {"os": "Windows", "osVersion": "10", "browserName": "Firefox", "sessionName": "Win10_Firefox"},
        {"os": "OS X", "osVersion": "Ventura", "browserName": "Safari", "sessionName": "Mac_Safari"},
        {"osVersion": "14", "deviceName": "iPhone 14", "browserName": "safari", "sessionName": "iOS_Safari"},
        {"osVersion": "12.0", "deviceName": "Samsung Galaxy S22", "browserName": "chrome", "sessionName": "Android_Chrome"}
    ]
    
    with ThreadPoolExecutor(max_workers=5) as executor:
        executor.map(run_browserstack_thread, environments)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--browserstack", action="store_true")
    args = parser.parse_args()
    
    if args.browserstack:
        run_browserstack_parallel()
    elif args.local:
        run_local()
    else:
        print("Specify mode: python main.py --local OR python main.py --browserstack")