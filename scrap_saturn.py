import time
import os
import random
from urllib.parse import quote
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from openpyxl import Workbook

# =================================================================
# 1) CONFIGURATION DU NAVIGATEUR (Le "Camouflage")
# =================================================================
options = uc.ChromeOptions()
# Empêche Chrome de demander à enregistrer les mots de passe (évite les popups)
options.add_argument('--password-store=basic')
# Indispensable pour éviter certains crashs sur Mac/Linux
options.add_argument('--no-sandbox')
# Désactive le blocage des fenêtres surgissantes
options.add_argument('--disable-popup-blocking')
# USER-AGENT : On fait croire au site qu'on est un humain sur un Mac standard
options.add_argument('--user-agent=Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36')

try:
    # On initialise le driver sur la version 144 de ton Chrome
    driver = uc.Chrome(version_main=144, options=options)
    # On définit un temps limite pour charger la page (30s) pour éviter que le script ne gèle
    driver.set_page_load_timeout(30)
    driver.maximize_window()
except Exception as e:
    print(f"Erreur de lancement : {e}")
    exit()

def wait_and_accept_cookies():
    """
    Logique : Saturn utilise un 'Shadow DOM' pour ses cookies. 
    On injecte du JavaScript directement dans le navigateur pour cliquer 
    sur le bouton, car Selenium standard ne peut pas 'voir' à l'intérieur du Shadow DOM.
    """
    try:
        # Pause aléatoire pour ne pas cliquer instantanément comme un robot
        time.sleep(random.uniform(4, 6)) 
        js_click = """
        const root = document.querySelector('#usercentrics-root');
        if (root && root.shadowRoot) {
            const btn = root.shadowRoot.querySelector('button[data-testid="uc-accept-all-button"]');
            if (btn) btn.click();
        }
        """
        driver.execute_script(js_click)
        print("Logique Cookie : Accepté via injection JS.")
        time.sleep(1)
    except:
        pass

# =================================================================
# 2) PRÉPARATION DU FICHIER EXCEL
# =================================================================
wb = Workbook()
ws = wb.active
ws.append(["Recherche", "Nom du Produit", "Prix Neuf", "Prix Reconditionné", "Lien"])

recherches = ["iphone 16 128gb", "iphone 16 pro 256gb", "iphone 15 128gb"]

# =================================================================
# 3) BOUCLE PRINCIPALE DE SCRAPING
# =================================================================
try:
    for recherche in recherches:
        # Sécurité : Si tu as fermé la fenêtre manuellement, on arrête proprement
        if not driver or not driver.window_handles:
            break

        print(f"\n--- Analyse de la recherche : {recherche} ---")
        # quote() permet de transformer les espaces en codes URL (ex: %20)
        url = f"https://www.saturn.de/de/search.html?query={quote(recherche)}"
        
        try:
            driver.get(url)
            wait_and_accept_cookies()
            
            # ATTENTE DYNAMIQUE : On attend max 20s que l'article apparaisse dans le code
            WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "article[data-test='mms-product-card']"))
            )
        except Exception as e:
            print(f"Saut de la recherche (Page longue à charger ou vide).")
            continue

        # SCROLL HUMAIN : On descend par petits coups aléatoires
        # Cela déclenche le 'Lazy Loading' (le site affiche les prix quand on passe devant)
        for _ in range(5):
            driver.execute_script(f"window.scrollBy(0, {random.randint(600, 900)});")
            time.sleep(random.uniform(1, 2))

        # On récupère tous les blocs 'article' trouvés sur la page
        articles = driver.find_elements(By.CSS_SELECTOR, "article[data-test='mms-product-card']")
        print(f"Extraction des données pour {len(articles)} produits...")

        for art in articles:
            try:
                # LOGIQUE SCROLL : On centre chaque article pour forcer l'affichage de son prix
                # behavior: 'smooth' imite un mouvement de souris humain
                driver.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'smooth'});", art)
                time.sleep(0.3)

                # --- Récupération du Nom ---
                nom = art.find_element(By.CSS_SELECTOR, "[data-test='product-title']").text.strip()

                # --- Récupération du Prix Neuf ---
                prix_neuf = "N/A"
                try:
                    # On utilise la classe spécifique 'dJKnju' que tu as trouvée
                    p_el = art.find_element(By.CSS_SELECTOR, "span[class*='dJKnju'], [data-test='branded-price-whole-value']")
                    prix_neuf = p_el.text.strip().replace('\xa0', ' ')
                except:
                    pass

                # --- Récupération du Prix Reconditionné ---
                prix_refurb = "N/A"
                try:
                    # On cherche le bloc avec l'icône durable/sustainable
                    refurb_el = art.find_element(By.CSS_SELECTOR, "[class*='sustainable']")
                    txt = refurb_el.text.lower()
                    if "ab" in txt:
                        # On coupe le texte pour ne garder que le montant après 'ab'
                        prix_refurb = txt.split("ab")[-1].strip().split(' ')[0] + " €"
                except:
                    pass

                # --- Récupération du Lien ---
                lien = art.find_element(By.CSS_SELECTOR, "a[data-test*='product-list-item-link']").get_attribute("href")

                # Écriture dans la ligne Excel
                ws.append([recherche, nom, prix_neuf, prix_refurb, lien])
                
            except:
                # Si un produit est une publicité ou bug, on passe au suivant
                continue

    # =================================================================
    # 4) SAUVEGARDE FINALE
    # =================================================================
    # expanduser("~") trouve automatiquement le dossier utilisateur (Mac ou Windows)
    path = os.path.join(os.path.expanduser("~"), "Desktop", "saturn_iphone_final.xlsx")
    wb.save(path)
    print(f"\n✅ TERMINÉ ! Le fichier a été créé ici : {path}")

except Exception as e:
    print(f"❌ Erreur critique : {e}")

finally:
    # On ferme tout proprement pour libérer la mémoire vive
    try:
        driver.quit()
    except:
        pass
