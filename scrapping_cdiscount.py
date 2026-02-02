# -*- coding: utf-8 -*-

import re
import requests
import csv
import os, sys
import time
from datetime import datetime
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from selenium.webdriver.support.wait import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import subprocess
import random
import platform
from itertools import islice
import unicodedata
from selenium.common.exceptions import StaleElementReferenceException
# ========================
# === CONSTANTES / CFG ===
# ========================

URL = "https://www.cdiscount.com/"
SEARCH_URL = "https://www.cdiscount.com/search/10/{}.html"

APPLE_MODELS = r"^[0-9]{2}$"
SAMSUNG_S = r"^s[0-9]{2}$"
Z_FOLD = r"^(z|fold[0-9]*)$"
HUAWEI_MATE = r"^(mate|x[0-9]*)$"
PURA = r"^(pura|[0-9]{2,3})$"
XIAOMI_NUM = r"^([0-9]{1,2}|mix|fold[0-9]*)$"



# Clés captcha (placeholder si besoin)
API_KEY = "48769c3dfb7194a2639f7f5627378bad"
SITE_KEY = "f6af350b-e1f0-4be9-847a-de731e69489a"

# Sélecteurs UI (2025) + fallbacks
HTML_SELECTORS = {
    # cookies
    "accept_condition": "footer_tc_privacy_button_2",

    # résultat recherche
    "product_container_css": "article",
    "product_tile_link_css": "a[href*='/telephonie/telephone-mobile/']",

    # pagination
    "next_page_xpath": "//a[@aria-label='Page suivante' or contains(., 'Suivante') or contains(., 'Suivant')]",

    # détail produit
    "product_title_h1": "h1",
    "price_variants": [
        "[data-testid='fpPrice'] span",
        ".fpPrice span",
        "[class*='price'] span",
        ".price",
        ".c-price",
    ],
    "seller_variants": [
        "[data-testid='sellerName']",
        "a[aria-controls='SellerLayer']",
        ".o-logoCDS",   # logo Cdiscount => Cdiscount
        "[data-testid='seller']",
    ],

    # textes possibles pour “plus d’offres”
    "more_offers_contains": [
        "offres neuves",
        "offres d'occasion",
        "autres offres",
        "plus d'offres"
    ],

    # page “offres”
    "seller_block_variants": [
        "a.slrName",
        "[data-testid='sellerName']",
        ".c-offer__seller a",
        "a[href*='Vendeur']",
    ],
    "seller_status_variants": [
        ".u-ml-sm",
        "[data-testid='sellerBadge']",
        ".c-badge",
    ],
    "seller_rating_note_variants": [
        ".c-stars-rating__note",
        "[data-testid='ratingValue']",
    ],
    "seller_rating_count_variants": [
        ".c-stars-rating__label",
        "[data-testid='ratingCount']",
    ],
    "seller_sales_number_variants": [
        ".u-text--body-small",
        ".c-offer__seller__sales"
    ],
    "delivery_fee_variants": [
        ".priceColor",
        "[data-testid='deliveryPrice']",
        ".c-delivery__price"
    ],

    # prix dans la page d’offres
    "offer_price_variants": [
        ".c-price.c-price--xl.c-price--promo",
        ".c-price.c-price--xl",
        ".c-price",
        "[data-testid='offerPrice']",
    ],
}

CSV_FILE = "./scraping_cdiscount.csv"
CSV_HEADER = [
    "Platform", "Product Name", "Price", "Product state",
    "Seller", "Seller Status", "Seller Rating", "Seller Rating Number",
    "Seller Sales Number", "Delivery Fee",
    "Timestamp", "Batch ID"
]

# =======================
# === ENV DISPLAY/XVFB ==
# =======================

def start_xvfb():
    if sys.platform == "darwin":  # macOS
         print("Xvfb non nécessaire sur macOS.")
         return None

    xvfb_process = subprocess.Popen(
        ["Xvfb", ":104", "-screen", "0", "1920x1080x24"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    os.environ["DISPLAY"] = ":104"
    return xvfb_process

# ===========================
# === CAPTCHA (placeholder) ==
# ===========================

def solve_captcha_if_present(driver):
    print("------------------solve_captcha_if_present--------------------")
    try:
        time.sleep(2)
        hc = driver.find_elements(By.CSS_SELECTOR, "[data-sitekey]")
        altcha = driver.find_elements(By.CSS_SELECTOR, "altcha-widget")
        if hc or altcha:
            print("⚠️ CAPTCHA détecté (hcaptcha/altcha). Tentative de continuer sans solveur.")
        else:
            print("No CAPTCHA detected, continuing with the next step.")
    except Exception as e:
        print(f"Error solving CAPTCHA: {e}")

# =========================
# === COOKIES / ACCUEIL ===
# =========================

def accept_condition(driver):
    print("------------------accept_condition--------------------")
    try:
        driver.get(URL)
        solve_captcha_if_present(driver)
        try:
            accept_button = WebDriverWait(driver, 8).until(
                EC.element_to_be_clickable((By.ID, HTML_SELECTORS["accept_condition"]))
            )
            driver.execute_script("arguments[0].scrollIntoView(true);", accept_button)
            time.sleep(0.2)
            accept_button.click()
            print("Conditions accepted.")
        except TimeoutException:
            print("No cookie dialog or already accepted.")
    except TimeoutException:
        print("Condition acceptance step – timeout.")

# ==================
# === RECHERCHE  ===
# ==================

def set_human_user_agent(driver):
    # UA “humain” + reset cookies pour limiter les bascules d’UI
    try:
        driver.delete_all_cookies()
    except Exception:
        pass
    try:
        driver.execute_cdp_cmd(
            "Network.setUserAgentOverride",
            {"userAgent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118.0.5993.88 Safari/537.36"}
        )
    except Exception:
        # si non supporté, on ignore (on a déjà mis un UA dans options)
        pass

def search_product(driver, search_query):
    print("------------------search_product--------------------")
    try:
        print("Searching for product:", search_query)
        set_human_user_agent(driver)
        driver.get(SEARCH_URL.format(search_query))
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, HTML_SELECTORS["product_container_css"]))
        )
        time.sleep(1.0)
        print("Search results page loaded.")
    except Exception as e:
        print(f"Error in searching product: {e}")

# ===================
# === FILTRES UI  ===
# ===================

def _click_filter_button_case_insensitive(driver, label_text, scope_xpath=None):
    txt = label_text.lower()
    scopes = [scope_xpath] if scope_xpath else [None]
    xpaths = [
        f"//button[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), '{txt}')]",
        f"//label[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), '{txt}')]/button",
        f"//span[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), '{txt}')]/ancestor::button[1]",
        f"//a[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), '{txt}')]",
        f"//div[@role='button'][contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), '{txt}')]",
    ]
    for scope in scopes:
        for xp in xpaths:
            try:
                full = xp if scope is None else scope + xp
                el = WebDriverWait(driver, 4).until(EC.element_to_be_clickable((By.XPATH, full)))
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
                time.sleep(0.2)
                driver.execute_script("arguments[0].click();", el)
                return True
            except Exception:
                continue
    return False



# =====================================
# === SCROLL POUR CHARGER LES ITEMS ===
# =====================================

def _progressive_scroll(driver, steps=6, pause=1.0):
    for i in range(steps):
        driver.execute_script("window.scrollBy(0, document.body.scrollHeight/6);")
        time.sleep(pause)

# ==============================
# === RÉCUPÉRATION DES LIENS ===
# ==============================



def safe_find_elements(driver, by, selector):
    """
    Réessaie en cas de stale element. Indispensable sur Cdiscount.
    """
    for _ in range(5):
        try:
            return driver.find_elements(by, selector)
        except StaleElementReferenceException:
            time.sleep(0.2)
    return []


def open_filter(driver, filter_name, timeout=20):
    """Ouvre un filtre Cdiscount (Marque, Couleur, Stockage, etc.)"""
    wait = WebDriverWait(driver, timeout)

    xpaths = [
       # f"//div[contains(@class,'facet-title')][normalize-space()='{filter_name}']",
      #  f"//button[contains(@class,'facet')][normalize-space()='{filter_name}']",
     #   f"//span[normalize-space()='{filter_name}']",
        f"//*[self::div or self::button or self::span][normalize-space()='{filter_name}']"
    #    f"//*[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'), '{filter_name.lower()}')]"
    ]

    header = None
    for xp in xpaths:
        try:
            header = wait.until(EC.element_to_be_clickable((By.XPATH, xp)))
            break
        except:
            continue

    if not header:
        raise Exception(f"[ERREUR] Impossible d’ouvrir le filtre : {filter_name}")

    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", header)
    try:
        header.click()
    except:
        driver.execute_script("arguments[0].click();", header)

    print(f"[OK] Filtre ouvert : {filter_name}")


def select_filter_value(driver, value, timeout=10):
    """Coche une valeur dans un filtre (ex : Apple)."""
    wait = WebDriverWait(driver, timeout)

    xp = (
        "//label"
        f"[contains(translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'), '{value.lower()}')]"
    )

    try:
        option = wait.until(EC.element_to_be_clickable((By.XPATH, xp)))
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", option)
        try:
            option.click()
        except:
            driver.execute_script("arguments[0].click();", option)
        print(f"[OK] Valeur cochée : {value}")
        time.sleep(3)
    except:
        raise Exception(f"[ERREUR] Impossible de cocher : {value}")



def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = text.lower()
    text = unicodedata.normalize("NFKD", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def extract_signature(product_name: str) -> dict:
    name = normalize_text(product_name)

    # Base → iPhone, Galaxy, Pixel, etc.
    base_map = {
        "iphone": "apple",
        "galaxy": "samsung",
        "pixel": "google",
        "xiaomi": "xiaomi",
        "huawei": "huawei",
        "oppo": "oppo"
    }

    # Détection de la base
    base = next((b for b in base_map.keys() if b in name), None)

    # Marque dérivée automatiquement
    marque = base_map.get(base) # type: ignore

    # --- Détection du modèle ---
    model = None

    # Samsung Galaxy → Sxx
    if base == "galaxy":
        match_samsung = re.search(r"\bs?([0-9]{2})\b", name)
        if match_samsung:
            model = "s" + match_samsung.group(1)

    # iPhone → modèles numériques
    if base == "iphone" and model is None:
        match_iphone = re.search(r"\b([0-9]{1,2})\b", name)
        if match_iphone:
            model = match_iphone.group(1)

    # pixel (Pixel 7, Pixel 8)
    if base == "pixel" and model is None:
        match_pixel = re.search(r"\b([0-9])\b", name)
        if match_pixel:
            model = match_pixel.group(1)

    # --- Capacité ---
    capacity = None
    match_cap = re.search(r"(64|128|256|512)\s*go|1\s*t[o]?", name)
    if match_cap:
        capacity = match_cap.group(0).replace(" ", "")

    # --- Couleur ---
    colors = ["noir", "bleu", "gris", "rouge", "argent", "violet", "jaune", "vert", "rose"]
    color = next((c for c in colors if c in name), None)

    # --- Variantes ---
    variants = [v for v in ["pro", "max", "ultra", "plus"] if v in name]

    return {
        "marque": marque,
        "base": base,
        "model": model,
        "capacity": capacity,
        "color": color,
        "variant": variants
    }


def build_dynamic_regex(sig: dict) -> str:
    """
    Crée un regex dynamique basé sur la signature du produit.
    Adapté aux URL Cdiscount de téléphones.
    """

    # Partie marque → peut devenir "(samsung-)?" ou "(apple-)?" etc.
    marque = sig["marque"] or ""
    if marque:
        marque_part = rf"({marque}-)?"
    else:
        marque_part = r""

    # Base : iphone, galaxy, pixel, etc.
    base = sig["base"] or ".*"

    # Modèle (ex : 17 pour iPhone 17)
    model = sig["model"] or ".*"

    # Variantes (pro, max, ultra…)
    if sig["variant"]:
        variant_regex = r"(?:-" + "-".join(sig["variant"]) + ")?"
    else:
        variant_regex = r"(?:-.*)?"

    # Regex final
    regex = (
        r"^https:\/\/www\.cdiscount\.com\/telephonie\/.*\/"
        + marque_part
        + base
        + r"-"
        + model
        + variant_regex
        + r"(?:[-/].*)?$"
    )

    return regex


def match_product_url(product_name: str, candidate_urls: list):
    sig = extract_signature(product_name)
    regex = build_dynamic_regex(sig)
    pattern = re.compile(regex)

    matched = [u for u in candidate_urls if pattern.match(u)]
    return matched



def get_products_url(driver, dict_phone, keep_going=True):
    print("------------------ get_products_url --------------------")

    # Résultat final : produit → meilleure URL
    product_to_url = {}

    try:
        for product_name, _ in dict_phone.items():
        #for product_name, _ in islice(dict_phone.items(), 5):

            print(f"\n=== Recherche d’un lien pour : {product_name} ===")
          
            page_number = 1
            keep_going = True
            collected = []

            # URL de recherche
            url = f"https://www.cdiscount.com/search/10/{product_name}.html"
            driver.get(url)
            time.sleep(random.uniform(1.0, 2.0))

            while keep_going and len(collected) < 20:   # max 20 liens
                print(f"  → Page {page_number}")

                WebDriverWait(driver, 12).until(
                    EC.presence_of_element_located(
                        (By.CSS_SELECTOR, HTML_SELECTORS["product_container_css"])
                    )
                )

                _progressive_scroll(driver, steps=2, pause=0.8)

                try:
                    link_elements = driver.find_elements(
                        By.CSS_SELECTOR, HTML_SELECTORS["product_tile_link_css"]
                    )
                except Exception:
                    link_elements = []


                collected_this_page=0
                # Collecter 10 liens max 
                for i in range(min(20, len(link_elements))):  # max 20 éléments
                    try:
                        elem = link_elements[i]
                        href = (elem.get_attribute("href") or "").strip()

                        if href and "cdiscount.com" in href and "/search/" not in href:
                            if href not in collected:
                                collected.append(href)
                                collected_this_page += 1

                    except StaleElementReferenceException:
                        # On ignore proprement — réparé
                        continue

                print(f"     → Total collecté : {len(collected)}")

                if len(collected) > 20:
                    break

                time.sleep(0.5)

                # Pagination
                next_btn = driver.find_elements(By.XPATH, HTML_SELECTORS["next_page_xpath"])
                if next_btn:
                    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", next_btn[0])
                    time.sleep(0.3)
                    driver.execute_script("arguments[0].click();", next_btn[0])
                    time.sleep(random.uniform(2.0, 3.5))
                    page_number += 1
                else:
                    keep_going = False


            # Sélection du meilleur lien via score
            best_url=match_product_url(product_name, collected)

            

            if best_url:
                print(f"✅ URL retenue pour {product_name} \n")
                product_to_url[product_name] = best_url
            else:
                print(f"❌ Aucun lien pertinent trouvé pour {product_name}\n")
                product_to_url[product_name] = ""

        print("\n----------------- Résultat final -----------------")
        i=0
        for p, u in product_to_url.items():
            if u:
                i+=1
        print(f" ---> {i} produits trouvés sur {len(product_to_url)}\n")
            

        return product_to_url

    except Exception as exc:
        print(f"❌ Erreur dans get_products_url : {exc}")
        return product_to_url    



# ===========================
# === DÉTAILS DU PRODUIT  ===
# ===========================

def _first_text(soup, selectors, default="N/A"):
    for css in selectors:
        el = soup.select_one(css)
        if el and el.get_text(strip=True):
            return el.get_text(strip=True)
    return default

def get_product_seller(soup):
    for css in HTML_SELECTORS["seller_variants"]:
        el = soup.select_one(css)
        if el:
            # logo Cdiscount => Cdiscount
            if getattr(el, "name", "") == "span" and "o-logoCDS" in el.get("class", []):
                return "Cdiscount"
            txt = el.get_text(strip=True)
            if txt:
                return txt
    return "N/A"

def scrape_product_details(driver, product_url):
    print("------------------scrape_product_details--------------------")
    try:
        driver.get(product_url)
        WebDriverWait(driver, 20).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
        time.sleep(1.2)

        soup = BeautifulSoup(driver.page_source, 'lxml')

        product_name_el = soup.select_one(HTML_SELECTORS["product_title_h1"])
        product_name = product_name_el.get_text(strip=True) if product_name_el else "N/A"
        print("Product Name:", product_name)

        if "Tiroir Carte" in product_name:
            print("⚠️ Accessoire ignoré (Tiroir Carte)")
            return None

        product_price = _first_text(soup, HTML_SELECTORS["price_variants"], default="N/A")
        product_seller = get_product_seller(soup)
        if product_seller == "Cdiscount":
            seller_status = "Vendu par Cdiscount"
        else:
            seller_status = "N/A"

        seller_rating = "N/A"
        seller_rating_number = "N/A"
        seller_sales_number = "N/A"
        delivery_fee = "Livraison à domicile ou en point retrait"

        return {
            "Platform": "Cdiscount",
            "name": product_name,
            "price": product_price,
            "seller": product_seller,
            "seller_status": seller_status,
            "seller_rating": seller_rating,
            "seller_rating_number": seller_rating_number,
            "seller_sales_number": seller_sales_number,
            "delivery_fee": delivery_fee,
            "timestamp": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        }
    except Exception as e:
        print(f"Error scraping product details: {e}")
        return None

# ==================================
# === OFFRES SUPPLÉMENTAIRES URL  ===
# ==================================

def get_more_offers_page(driver):
    print("------------------get_more_offers_page--------------------")
    try:
        for t in HTML_SELECTORS["more_offers_contains"]:
            try:
                # Utiliser des guillemets doubles dans XPath pour éviter les conflits d'apostrophes
                lower_txt = t.lower()
                xpath_expr = (
                    f"//a[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'), \"{lower_txt}\")]"
                    f" | //button[contains(translate(., 'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'), \"{lower_txt}\")]"
                )
                el = WebDriverWait(driver, 4).until(
                    EC.element_to_be_clickable((By.XPATH, xpath_expr))
                )
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
                time.sleep(0.2)
                driver.execute_script("arguments[0].click();", el)
                time.sleep(2.0)
                print("Clicked on 'More Offers' link.")
                return driver.current_url
            except TimeoutException:
                continue
        print("No more offers link found.")
        return None
    except Exception as e:
        print(f"Error in getting more offers page: {e}")
        return None

# =========================
# === PAGINATION OFFRES ===
# =========================

def submit_next_page(driver):
    try:
        next_btns = driver.find_elements(By.XPATH, HTML_SELECTORS["next_page_xpath"])
        if next_btns:
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", next_btns[0])
            time.sleep(0.2)
            driver.execute_script("arguments[0].click();", next_btns[0])
            print("Next offers page submitted via button.")
            time.sleep(random.uniform(2.0, 3.5))
            return True
        # fallback ancienne UI
        current = driver.find_element(By.ID, "PaginationCurrentPageNumber").get_attribute("value")
        total = driver.find_element(By.NAME, "Pagination.TotalPageCount").get_attribute("value")
        current, total = int(current), int(total)
        print("Current page number:", current)
        print("Total page count:", total)
        if current < total:
            next_page = current + 1
            driver.execute_script("""
                document.getElementById('PaginationCurrentPageNumber').value = arguments[0];
            """, next_page)
            next_btn = WebDriverWait(driver, 6).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, "#OfferListPaginationForm a[data-page].mpNext"))
            )
            driver.execute_script("arguments[0].click();", next_btn)
            print(f"Next page {next_page} submitted.")
            time.sleep(random.uniform(2.0, 3.5))
            return True
        else:
            print("Already on the last page, no next page to submit.")
            return False
    except Exception as e:
        print(f"Error submitting next page: {e}")
        return False

# ======================================
# === FETCH (VENDEURS & PRIX) OFFRES ===
# ======================================

def _select_all_texts(soup, css_list):
    out = []
    for css in css_list:
        for el in soup.select(css):
            txt = el.get_text(strip=True)
            if txt:
                out.append(txt)
    return out

def fetch_data_from_pages(driver, url, html_selector, data_type):
    if not url:
        print(f"No valid URL for fetching {data_type}.")
        return []

    fetched_data = []
    go_to_next_page = False

    while url:
        try:
            if not go_to_next_page:
                driver.get(url)
            WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
            time.sleep(1.0)

            soup = BeautifulSoup(driver.page_source, 'lxml')

            if data_type == 'sellers':
                sellers_txt = []
                for css in HTML_SELECTORS["seller_block_variants"]:
                    for el in soup.select(css):
                        t = el.get_text(strip=True)
                        if t:
                            sellers_txt.append(t)

                if not sellers_txt:
                    for img in soup.select("img[alt='Cdiscount']"):
                        sellers_txt.append("Cdiscount")

                seller_statuses       = _select_all_texts(soup, HTML_SELECTORS["seller_status_variants"])
                seller_ratings        = _select_all_texts(soup, HTML_SELECTORS["seller_rating_note_variants"])
                seller_rating_numbers = _select_all_texts(soup, HTML_SELECTORS["seller_rating_count_variants"])
                seller_sales_numbers  = _select_all_texts(soup, HTML_SELECTORS["seller_sales_number_variants"])
                delivery_fees         = _select_all_texts(soup, HTML_SELECTORS["delivery_fee_variants"])

                max_len = len(sellers_txt)
                def pad(arr):
                    while len(arr) < max_len:
                        arr.append("N/A")
                    return arr[:max_len]

                seller_statuses       = pad(seller_statuses)
                seller_ratings        = pad(seller_ratings)
                seller_rating_numbers = pad(seller_rating_numbers)
                seller_sales_numbers  = pad(seller_sales_numbers)
                delivery_fees         = pad(delivery_fees)

                for i in range(max_len):
                    s_name  = sellers_txt[i]
                    s_stat  = seller_statuses[i]
                    s_rate  = seller_ratings[i]
                    s_rateN = seller_rating_numbers[i]
                    s_sales = seller_sales_numbers[i]
                    s_deliv = delivery_fees[i]
                    fetched_data.append((s_name, s_stat, s_rate, s_rateN, s_sales, s_deliv))

                print("Fetched Sellers Data:", fetched_data)

            else:  # prices
                prices = _select_all_texts(soup, HTML_SELECTORS["offer_price_variants"])
                fetched_data.extend(prices)
                print("Fetched Prices Data:", fetched_data)

            if submit_next_page(driver):
                go_to_next_page = True
                continue
            else:
                break

        except Exception as e:
            print(f"Error fetching {data_type}: {e}")
            break

    return fetched_data

# =========================
# === ÉCRITURE DU CSV   ===
# =========================

def write_combined_data_to_csv(
    sellers, prices, product_data,
    csv_file=CSV_FILE,
    write_product_details=True,
    batch_id=0
):
    os.makedirs(os.path.dirname(csv_file), exist_ok=True)
    file_exists = os.path.isfile(csv_file)

    if product_data is None and write_product_details:
        print("⚠️ product_data is None, skipping write.")
        return

    with open(csv_file, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=';', quoting=csv.QUOTE_MINIMAL)

        if write_product_details and (not file_exists):
            writer.writerow(CSV_HEADER)

        # ligne produit simple
        if write_product_details and product_data:
            pname_low = product_data["name"].lower() if product_data["name"] else ""
            if "reconditionné" in pname_low:
                m = re.search(r"reconditionné\s*-\s*(.+?)\s*état", pname_low)
                product_state = f"Reconditionné - {m.group(1)}" if m else "Reconditionné"
            else:
                product_state = "Neuf"

            writer.writerow([
                product_data["Platform"],
                product_data["name"],
                product_data["price"],
                product_state,
                product_data.get("seller", ""),
                product_data.get("seller_status", ""),
                product_data.get("seller_rating", ""),
                product_data.get("seller_rating_number", ""),
                product_data.get("seller_sales_number", ""),
                product_data.get("delivery_fee", ""),
                product_data["timestamp"],
                batch_id
            ])
            print("Product details (without additional offers) written to CSV.")

        # offres (vendeur + prix)
        if sellers and prices and product_data:
            min_length = min(len(sellers), len(prices))
            pname_low = product_data["name"].lower() if product_data["name"] else ""
            if "reconditionné" in pname_low:
                m = re.search(r"reconditionné\s*-\s*(.+?)\s*état", pname_low)
                product_state = f"Reconditionné - {m.group(1)}" if m else "Reconditionné"
            else:
                product_state = "Neuf"

            for i in range(min_length):
                s = sellers[i]  # (name, status, rating, rating_num, sales_num, delivery)
                writer.writerow([
                    "Cdiscount",
                    product_data["name"],
                    prices[i],
                    product_state,
                    s[0], s[1], s[2], s[3], s[4], s[5],
                    datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
                    batch_id
                ])

    print(f"Data written to {csv_file}")













        


# ==============
# === MAIN   ===
# ==============

def _init_csv_and_batch(csv_file=CSV_FILE):
    os.makedirs(os.path.dirname(csv_file), exist_ok=True)
    batch_id = 0
    print("Initializing batch_id from CSV file...")
    if os.path.isfile(csv_file):
        try:
            with open(csv_file, "r", newline="", encoding="utf-8") as f:
                lines = [line for line in f if line.strip()]
            for line in reversed(lines):
                parts = line.strip().split(";")
                if not parts:
                    continue
                last_col = parts[-1]
                if last_col.isdigit():
                    batch_id = int(last_col) + 1
                    print(f"Starting with batch_id: {batch_id}, found from CSV.")
                    break
        except Exception as e:
            print(f"Error reading the CSV file ({e}), starting with batch_id 0.")
    else:
        print("CSV file does not exist, starting with batch_id 0.")
        with open(csv_file, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f, delimiter=';', quoting=csv.QUOTE_MINIMAL)
            writer.writerow(CSV_HEADER)
            print("CSV file created with header.")
    return batch_id

def _start_driver():
    chrome_options = Options()
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--window-size=1920,1080")
    chrome_options.add_argument("--disable-blink-features=AutomationControlled")
    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    chrome_options.add_experimental_option('useAutomationExtension', False)
    chrome_options.add_argument(
        "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118.0.5993.88 Safari/537.36"
    )
    driver = webdriver.Chrome(options=chrome_options)
    return driver

def main():
    csv_file = CSV_FILE
    batch_id = _init_csv_and_batch(csv_file)
    driver = _start_driver()

    import pandas as pd
    selection= pd.read_excel('Smartphone selection.xlsx', sheet_name='Sheet1')

    selection_phone = [
    selection['Unnamed: 1'][i].strip()
    for i in range(len(selection))
    if selection['Unnamed: 1'].notna().iloc[i]
]


    dict_phone = {}
    for phone in selection_phone:
        marque = ''
        if phone.startswith('S') or phone.startswith('Z')  :
            marque = 'Samsung'
            phone= f"{marque} {phone}"
        if phone.startswith('Iphone'):
            marque = 'Apple'
        if phone.startswith('Xiaomi') or phone.startswith('Mix'):
            marque = 'Xiaomi'
            phone= f"{marque} {phone}"
        if phone.startswith('Pura') or phone.startswith('Mate') or phone.startswith('P50'):
            marque= 'Hauwei'
            phone= f"{marque} {phone}"
        dict_phone[phone] = marque

    try:
      
        print(f"Recherche de tout les iphones...")

        print("Récupération des liens produits...")
        product_urls = get_products_url(driver, dict_phone)
        print("\n\n ---- Recherche des infos... ---- ")
      


        print(f"Starting\n\n")

        k = 0
        for product_name, product_url in product_urls.items():
            print(f"\nNow at product {k} / {len(product_urls)} \n----- {product_name} ----- \n")
            k += 1
            if product_url:
             product_url=product_url[0]
             product_data = scrape_product_details(driver, product_url)
             if not product_data:
                continue

             other_offers_url = get_more_offers_page(driver)
             if other_offers_url:
                sellers = fetch_data_from_pages(driver, other_offers_url, 'seller_name', 'sellers')
                prices = fetch_data_from_pages(driver, other_offers_url, 'get_price', 'prices')
                if sellers and prices:
                    write_combined_data_to_csv(sellers, prices, product_data, csv_file, write_product_details=False, batch_id=batch_id)
                else:
                    write_combined_data_to_csv([], [], product_data, csv_file, write_product_details=True, batch_id=batch_id)
             else:
                write_combined_data_to_csv([], [], product_data, csv_file, write_product_details=True, batch_id=batch_id)

            time.sleep(random.uniform(2, 5))

        print("Cycle fini, pour le batch_id", batch_id)

    except Exception as e:
        print(f"An error occurred: {e}")

    finally:
        try:
            driver.quit()
        except Exception:
            pass

# =====================
# === ENTRY POINT   ===
# =====================

if __name__ == "__main__":
    xvfb = start_xvfb()
    try:
        main()
    finally:
        if xvfb:
            xvfb.terminate()
            xvfb.wait()