import time
import random
import re
from datetime import datetime

import pandas as pd
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


# =========================
# CONFIG
# =========================
BASE_URL = "https://www.saturn.de"
START_URL = "https://www.saturn.de/de"  # page d'accueil

# Mets ici TA liste (celle que tu as dans ton Excel)
SEARCH_QUERIES = [
    "iphone 16 256gb",
    "iphone 16 128gb",
    "iphone 16 plus 512gb",
    "iphone 16 plus 256gb",
    "iphone 16 plus 128gb",
    "iphone 16 pro 1tb",
    "iphone 16 pro 512gb",
]

MAX_PRODUCTS_PER_QUERY = 12        # limite pour éviter de trop déclencher l'anti-bot
SCROLL_ROUNDS = 10                 # nombre de scrolls sur page résultats
TYPING_DELAY_RANGE = (0.06, 0.14)  # frappe "humaine"
SMALL_WAIT_RANGE = (0.5, 1.2)
PAGELOAD_WAIT = 12                 # secondes max
OUTFILE = "/Users/saramitrab/Desktop/saturn.xlsx"


# =========================
# UTILITAIRES
# =========================
def human_sleep(a=0.5, b=1.2):
    time.sleep(random.uniform(a, b))


def slow_type(element, text):
    for ch in text:
        element.send_keys(ch)
        time.sleep(random.uniform(*TYPING_DELAY_RANGE))


def is_blocked_page(driver):
    """
    Détecte :
    - Cloudflare/captcha
    - page d'erreur Saturn "Ups! Etwas ist schiefgelaufen!"
    - pages sans résultats mais avec concat chelou dans la recherche
    """
    src = driver.page_source.lower()
    title = (driver.title or "").lower()
    url = (driver.current_url or "").lower()

    # Captcha / Cloudflare
    if "cloudflare" in src or "captcha" in src or "verification" in src:
        return True, "captcha/cloudflare"

    # Page erreur Saturn
    if "ups! etwas ist schiefgelaufen" in src or "etwas ist schiefgelaufen" in src:
        return True, "page erreur saturn"

    # Pages bloquées / anti bot parfois
    if "access denied" in title or "forbidden" in title:
        return True, "access denied"

    # URL bizarre / pas nécessaire, mais utile
    if "search.html" in url and "query=" in url and ("%20" in url or "iphone" in url):
        # ça peut être normal, donc on ne bloque pas ici
        pass

    return False, ""


def wait_user_to_solve_block(driver, reason):
    print(f"\n⚠️ BLOQUÉ ({reason}).")
    print("➡️ Dans la fenêtre Chrome automatisée :")
    print("   - si tu vois un CAPTCHA / verification : fais-le")
    print("   - si tu vois une page 'Ups! ...' : refresh (Cmd+R) ou attends 10-20s")
    input("✅ Quand c'est bon, reviens au terminal et appuie sur Entrée pour continuer...")


def safe_get_text(driver, selectors):
    """
    Essaie plusieurs sélecteurs (CSS ou XPATH).
    selectors = [("css", "...."), ("xpath", "...."), ...]
    """
    for how, sel in selectors:
        try:
            if how == "css":
                el = driver.find_element(By.CSS_SELECTOR, sel)
            else:
                el = driver.find_element(By.XPATH, sel)
            txt = (el.text or "").strip()
            if txt:
                return txt
        except Exception:
            continue
    return ""


def normalize_price(text):
    """
    Ex: "1.099,00 €" -> "1099.00"
    """
    if not text:
        return ""
    t = text.replace("\u00a0", " ").strip()
    # garde chiffres + séparateurs
    m = re.findall(r"[\d\.,]+", t)
    if not m:
        return ""
    raw = m[0]
    # format allemand: 1.099,00 -> 1099.00
    raw = raw.replace(".", "").replace(",", ".")
    return raw


# =========================
# SELENIUM SETUP
# =========================
def make_driver():
    chrome_options = Options()
    # Important : laisse en visible (pas headless), sinon blocage quasi assuré
    chrome_options.add_argument("--start-maximized")
    chrome_options.add_argument("--disable-blink-features=AutomationControlled")
    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    chrome_options.add_experimental_option("useAutomationExtension", False)

    driver = webdriver.Chrome(options=chrome_options)
    driver.set_page_load_timeout(PAGELOAD_WAIT)
    return driver


# =========================
# ETAPES NAVIGATION
# =========================
def accept_cookies_if_present(driver):
    """
    Selon les sessions, Saturn affiche un popup cookies.
    On tente quelques boutons typiques.
    """
    candidates = [
        ("xpath", "//button[contains(., 'Akzeptieren')]"),
        ("xpath", "//button[contains(., 'Alle akzeptieren')]"),
        ("xpath", "//button[contains(., 'Tout accepter')]"),
        ("xpath", "//button[contains(., 'Accepter')]"),
        ("xpath", "//button[contains(., 'OK')]"),
    ]
    for how, sel in candidates:
        try:
            if how == "xpath":
                btn = WebDriverWait(driver, 3).until(EC.element_to_be_clickable((By.XPATH, sel)))
            else:
                btn = WebDriverWait(driver, 3).until(EC.element_to_be_clickable((By.CSS_SELECTOR, sel)))
            btn.click()
            human_sleep(0.6, 1.2)
            return
        except Exception:
            continue


def get_search_input(driver):
    """
    Tu as montré dans DevTools : input id="search-form"
    Mais parfois Saturn change le DOM => on met des fallbacks.
    """
    selectors = [
        (By.CSS_SELECTOR, "input#search-form"),
        (By.CSS_SELECTOR, "input[id='search-form']"),
        (By.CSS_SELECTOR, "div[data-test='mms-searchbox'] input"),
        (By.XPATH, "//input[@id='search-form']"),
        (By.XPATH, "//input[contains(@id,'search') and (@role='combobox' or @type='text')]"),
    ]
    last_err = None
    for by, sel in selectors:
        try:
            el = WebDriverWait(driver, 10).until(EC.presence_of_element_located((by, sel)))
            WebDriverWait(driver, 10).until(EC.element_to_be_clickable((by, sel)))
            return el
        except Exception as e:
            last_err = e
    raise last_err


def clear_search_bar(driver, search_input):
    """
    Le problème que tu as : la recherche s'accumule.
    => On fait :
    - click
    - Ctrl+A + Backspace
    - si bouton X visible, on clique aussi
    """
    search_input.click()
    human_sleep(*SMALL_WAIT_RANGE)

    # Ctrl+A (sur Mac, Selenium marche souvent avec CONTROL)
    search_input.send_keys(Keys.CONTROL, "a")
    human_sleep(0.05, 0.12)
    search_input.send_keys(Keys.BACKSPACE)
    human_sleep(0.2, 0.5)

    # Bouton X (clear) - basé sur ton screenshot: span.sc-... (variable)
    # On utilise un xpath robuste : bouton qui contient un svg "x" / aria-label "clear" etc.
    x_candidates = [
        ("xpath", "//form[contains(@data-test,'search-form')]//button[contains(@aria-label,'clear') or contains(@aria-label,'löschen') or contains(@aria-label,'clear')]"),
        ("xpath", "//div[@data-test='mms-searchbox']//button"),
        ("xpath", "//div[@data-test='mms-searchbox']//*[name()='svg']/ancestor::button[1]"),
        ("xpath", "//div[@data-test='mms-searchbox']//*[name()='svg']/ancestor::*[self::button or self::span][1]"),
    ]
    for how, sel in x_candidates:
        try:
            btn = driver.find_element(By.XPATH, sel)
            if btn.is_displayed():
                btn.click()
                human_sleep(0.2, 0.6)
                break
        except Exception:
            continue

    # Re-nettoyage pour être sûr
    search_input.click()
    search_input.send_keys(Keys.CONTROL, "a")
    search_input.send_keys(Keys.BACKSPACE)
    human_sleep(0.2, 0.6)


def submit_search(driver, search_input, query):
    clear_search_bar(driver, search_input)
    slow_type(search_input, query)
    human_sleep(0.2, 0.6)
    search_input.send_keys(Keys.ENTER)
    human_sleep(1.0, 1.8)


def collect_product_links_from_results(driver, limit=12):
    """
    Récupère des liens produits depuis la page de recherche.
    On scroll pour charger plus.
    On prend des <a href="/de/product/..."> ou similaires.
    """
    links = []
    seen = set()

    # On laisse la page se poser
    human_sleep(1.2, 2.2)

    for _ in range(SCROLL_ROUNDS):
        blocked, reason = is_blocked_page(driver)
        if blocked:
            wait_user_to_solve_block(driver, reason)

        # collecte de liens
        anchors = driver.find_elements(By.XPATH, "//a[contains(@href, '/de/product/')]")
        for a in anchors:
            try:
                href = a.get_attribute("href")
                if href and href.startswith("http") and href not in seen:
                    seen.add(href)
                    links.append(href)
                    if len(links) >= limit:
                        return links
            except Exception:
                continue

        # scroll down
        driver.execute_script("window.scrollBy(0, 900);")
        human_sleep(0.8, 1.5)

    return links[:limit]


def scrape_product_page(driver, product_url):
    """
    Ouvre la page produit dans le même onglet et scrape :
    - nom
    - prix
    - vendeur (si présent, sinon Saturn)
    """
    driver.get(product_url)
    human_sleep(1.0, 1.8)

    blocked, reason = is_blocked_page(driver)
    if blocked:
        wait_user_to_solve_block(driver, reason)
        driver.get(product_url)
        human_sleep(1.0, 1.8)

    name = safe_get_text(driver, [
        ("css", "h1"),
        ("xpath", "//h1"),
    ])

    price_txt = safe_get_text(driver, [
        # Plusieurs patterns possibles selon Saturn
        ("css", "meta[itemprop='price']"),
        ("xpath", "//meta[@itemprop='price']"),
        ("xpath", "//*[contains(@class,'price') and contains(., '€')]"),
        ("xpath", "//span[contains(., '€') and (contains(@class,'price') or contains(@data-test,'price'))]"),
    ])

    # meta price => c'est dans "content"
    if price_txt == "":
        try:
            meta_price = driver.find_element(By.CSS_SELECTOR, "meta[itemprop='price']")
            price_txt = meta_price.get_attribute("content") or ""
        except Exception:
            pass

    price_norm = normalize_price(price_txt)

    seller = safe_get_text(driver, [
        ("xpath", "//*[contains(.,'Verkäufer') or contains(.,'Sold by') or contains(.,'Vendeur')]/following::*[1]"),
        ("xpath", "//*[contains(@data-test,'seller') or contains(@class,'seller')]"),
    ])
    if not seller:
        seller = "Saturn"  # fallback

    return {
        "product_url": product_url,
        "name": name,
        "price_raw": price_txt,
        "price": price_norm,
        "seller": seller
    }


# =========================
# MAIN
# =========================
def main():
    driver = make_driver()
    rows = []

    try:
        driver.get(START_URL)
        human_sleep(1.2, 2.0)

        blocked, reason = is_blocked_page(driver)
        if blocked:
            wait_user_to_solve_block(driver, reason)

        accept_cookies_if_present(driver)

        # On récupère la barre de recherche UNE fois (même onglet)
        search_input = get_search_input(driver)

        for i, query in enumerate(SEARCH_QUERIES, start=1):
            print(f"\nRecherche : {query}")

            blocked, reason = is_blocked_page(driver)
            if blocked:
                wait_user_to_solve_block(driver, reason)

            # Re-trouver le champ (parfois DOM refresh)
            try:
                search_input = get_search_input(driver)
            except Exception:
                driver.get(START_URL)
                human_sleep(1.0, 1.8)
                accept_cookies_if_present(driver)
                search_input = get_search_input(driver)

            submit_search(driver, search_input, query)

            blocked, reason = is_blocked_page(driver)
            if blocked:
                wait_user_to_solve_block(driver, reason)

            # Petit check "aucun résultat" (si Saturn le montre)
            page_src = driver.page_source.lower()
            if "aucun résultat" in page_src or "keine ergebnisse" in page_src:
                print("→ Aucun résultat (ou page filtrée). On tente quand même de récupérer les cartes similaires.")
                # on continue quand même, parfois il y a des produits "similaires"

            links = collect_product_links_from_results(driver, limit=MAX_PRODUCTS_PER_QUERY)

            if not links:
                print("→ Aucun lien produit détecté (probablement page bloquée ou structure différente).")
            else:
                print(f"→ {len(links)} produits détectés, scraping des pages produit...")

            for idx, url in enumerate(links, start=1):
                try:
                    data = scrape_product_page(driver, url)
                    data["query"] = query
                    data["rank"] = idx
                    data["scraped_at"] = datetime.now().isoformat(timespec="seconds")
                    rows.append(data)
                    print(f"  - OK #{idx}: {data.get('price_raw','')} | {data.get('seller','')}")
                except Exception as e:
                    print(f"  - ERREUR #{idx}: {url} | {e}")

                # retour page résultats sans ouvrir de nouvel onglet :
                # on revient en arrière plutôt que driver.get(search...) (plus stable)
                try:
                    driver.back()
                    human_sleep(0.8, 1.4)
                except Exception:
                    pass

            # Pause anti-bot toutes les 2 recherches
            if i % 2 == 0:
                pause = random.randint(45, 80)
                print(f"\nPause humaine {pause}s (anti-bot)...")
                time.sleep(pause)

        # Export Excel (même si rows vide, on écrit au moins les colonnes)
        df = pd.DataFrame(rows, columns=[
            "query", "rank", "name", "price_raw", "price", "seller", "product_url", "scraped_at"
        ])
        df.to_excel(OUTFILE, index=False)

        print(f"\nFichier créé : {OUTFILE}")
        print(f"Lignes écrites : {len(df)}")

    finally:
        # Laisse ouvert si tu veux inspecter, sinon décommente:
        # driver.quit()
        pass


if __name__ == "__main__":
    main()
