#!/usr/bin/env python
import os
import json
import re
import unicodedata
import threading
from pathlib import Path
from datetime import datetime
from io import BytesIO
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, scrolledtext
from PIL import Image
import numpy as np
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv 

# .env dosyasını yükle
load_dotenv()

# Config - .env'den oku
N8N_WEBHOOK_URL = os.getenv("N8N_WEBHOOK_URL", "")
N8N_AUTH_TYPE = os.getenv("N8N_WEBHOOK_AUTH_TYPE", "")
N8N_USER = os.getenv("N8N_WEBHOOK_AUTH_USER", "")
N8N_PASS = os.getenv("N8N_WEBHOOK_AUTH_PASS", "")

# Environment değerlerini kontrol et
print(f"🔍 Environment Kontrol:")
print(f"  N8N_WEBHOOK_URL: {'✅ Ayarlı' if N8N_WEBHOOK_URL else '❌ Eksik'}")
print(f"  N8N_AUTH_TYPE: {N8N_AUTH_TYPE}")
print(f"  N8N_USER: {'✅ Ayarlı' if N8N_USER else '❌ Eksik'}")
print(f"  N8N_PASS: {'✅ Ayarlı' if N8N_PASS else '❌ Eksik'}")

# OCR Engine - fallback ile
try:
    from ocr_engine import OcrEngine
    OCR_ENGINE = OcrEngine()
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False
    print("⚠️ OcrEngine modülü bulunamadı, fallback kullanılacak")

# Config
N8N_WEBHOOK_URL = os.getenv("N8N_WEBHOOK_URL", "")
N8N_AUTH_TYPE = os.getenv("N8N_WEBHOOK_AUTH_TYPE", "")
N8N_USER = os.getenv("N8N_WEBHOOK_AUTH_USER", "")
N8N_PASS = os.getenv("N8N_WEBHOOK_AUTH_PASS", "")

CUSTOMER_FILE = "customers.json"
OUTPUT_DIR = Path("output")
OUTPUT_DIR.mkdir(exist_ok=True)

PAGE_URL_TEMPLATE = "https://www.gazeteoku.com/gazeteler/{date}/milli-gazete-gazetesi-manseti"
TODAY = datetime.now().strftime("%Y-%m-%d")
PAGE_URL = PAGE_URL_TEMPLATE.format(date=TODAY)

# Fallback OCR için EasyOCR
if not OCR_AVAILABLE:
    try:
        import easyocr # type: ignore
        FALLBACK_READER = easyocr.Reader(['tr', 'en'])
        print("✅ EasyOCR fallback hazır")
    except ImportError:
        FALLBACK_READER = None
        print("❌ EasyOCR da bulunamadı, OCR kullanılamayacak")

class PipelineLogger:
    """Thread-safe logging"""
    def __init__(self, text_widget=None):
        self.text_widget = text_widget
        self.lock = threading.Lock()
    
    def log(self, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        log_msg = f"[{ts}] {msg}"
        
        with self.lock:
            print(log_msg)
            if self.text_widget:
                self.text_widget.insert(tk.END, log_msg + "\n")
                self.text_widget.see(tk.END)
                self.text_widget.update_idletasks()

logger = PipelineLogger()

def load_customers():
    try:
        with open(CUSTOMER_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get("musteriler", [])
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    except Exception as e:
        logger.log(f"Müşteri yükleme hatası: {e}")
        return []

def save_customers(customers):
    try:
        with open(CUSTOMER_FILE, "w", encoding="utf-8") as f:
            json.dump({"musteriler": customers}, f, indent=4, ensure_ascii=False)
        logger.log("Müşteriler kaydedildi")
    except Exception as e:
        logger.log(f"Müşteri kaydetme hatası: {e}")

def download_image_from_page(url):
    logger.log(f"Sayfa açılıyor: {url}")
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        r = requests.get(url, headers=headers, timeout=20)
        r.raise_for_status()
        
        soup = BeautifulSoup(r.content, "html.parser")
        imgs = soup.find_all("img")
        
        for img in imgs:
            src = img.get("data-src") or img.get("src")
            if not src:
                continue
            if any(x in src.lower() for x in ['logo', 'blank', 'icon', 'avatar']):
                continue
            
            # URL düzeltme
            if src.startswith("//"):
                src = "https:" + src
            elif src.startswith("/"):
                src = "https://www.gazeteoku.com" + src
            elif not src.startswith("http"):
                src = "https://www.gazeteoku.com/" + src
            
            logger.log(f"Resim bulundu, indiriliyor: {src[:80]}...")
            
            try:
                img_resp = requests.get(src, headers=headers, timeout=20)
                img_resp.raise_for_status()
                image = Image.open(BytesIO(img_resp.content)).convert("RGB")
                logger.log("✅ Görsel başarıyla indirildi")
                return image
            except Exception as e:
                logger.log(f"Görsel indirme hatası: {e}")
                continue
        
        logger.log("❌ Uygun görsel bulunamadı.")
        return None
        
    except Exception as e:
        logger.log(f"❌ Sayfa yükleme hatası: {e}")
        return None

def extract_text_with_ocr(image):
    try:
        if OCR_AVAILABLE:
            text = OCR_ENGINE.process(image)
        elif FALLBACK_READER:
            # EasyOCR fallback
            img_array = np.array(image)
            if len(img_array.shape) == 3:
                img_array = img_array[:, :, ::-1]  # RGB to BGR
            results = FALLBACK_READER.readtext(img_array)
            text = ' '.join([result[1] for result in results])
        else:
            return "OCR motoru bulunamadı"
        
        logger.log(f"✅ OCR tamamlandı, {len(text)} karakter alındı.")
        return text
    except Exception as e:
        logger.log(f"❌ OCR hatası: {e}")
        return ""

def clean_ocr_text(text):
    if not text:
        return ""
    
    # Temel temizlik
    text = re.sub(r'[|¦¬¢©«»]', '', text)
    
    # Tire ile bölünmüş kelimeleri birleştir
    text = re.sub(r'(\w)-\s*\n\s*(\w)', r'\1\2', text)
    
    # Paragraf bazında temizlik
    parts = [p.strip() for p in re.split(r'\n{2,}', text)]
    cleaned_paragraphs = []
    
    for p in parts:
        single = " ".join(p.split())
        if single:
            cleaned_paragraphs.append(single)
    
    return "\n\n".join(cleaned_paragraphs)

def normalize_for_search(s):
    if not s:
        return ""
    mapping = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    s = s.translate(mapping)
    s = unicodedata.normalize('NFKD', s).encode('ASCII', 'ignore').decode('ASCII')
    return s.lower()

def ensure_e164(phone):
    if not phone:
        return ""
    digits = re.sub(r'\D', '', str(phone))
    if not digits:
        return ""
    
    if len(digits) == 10:
        return "90" + digits
    elif len(digits) == 11 and digits.startswith("0"):
        return "90" + digits[1:]
    elif digits.startswith("90") and len(digits) >= 11:
        return "" + digits
    elif str(phone).startswith(""):
        return phone
    
    return "" + digits if digits else ""

def build_message(customer, matches, is_vip=False):
    # En fazla 3 context al
    contexts = []
    for m in matches[:3]:
        ctx = m["context"].strip()
        if ctx and ctx not in contexts:
            contexts.append(ctx)
    
    context_block = "\n\n".join(contexts) if contexts else "İlgili içerik bulunamadı."
    
    if is_vip:
        return f"""ÖZEL HABER BİLDİRİMİ – {customer['name']}

Sayın {customer['name']},

İlgi alanlarınızla doğrudan ilişkili içerik tespit edilmiştir:

{context_block}

Toplam {len(matches)} başlıkta eşleşme bulunmaktadır.

"""
    else:
        return f"""HABER BİLDİRİMİ – {customer['name']}

Merhaba {customer['name']},

İlgi alanlarınıza uygun içerikler tespit edilmiştir:

{context_block}

Toplam {len(matches)} başlıkta eşleşme bulunmaktadır.

"""

def match_customers(text, customers):
    matches_out = []
    if not text or not customers:
        return matches_out
    
    search_text = normalize_for_search(text)
    
    for customer in customers:
        keywords = customer.get("keywords", [])
        found_matches = []
        
        for kw in keywords:
            n_kw = normalize_for_search(kw)
            if n_kw and n_kw in search_text:
                # Context çıkar
                pattern = re.compile(re.escape(kw), flags=re.IGNORECASE)
                match = pattern.search(text)
                
                if match:
                    start = max(0, match.start() - 80)
                    end = min(len(text), match.end() + 80)
                    context = text[start:end].strip()
                    found_matches.append({"keyword": kw, "context": context})
        
        if found_matches:
            matches_out.append({
                "customer": customer, 
                "matches": found_matches
            })
    
    return matches_out

def send_to_n8n(customer, message):
    if not N8N_WEBHOOK_URL:
        logger.log("⚠️ N8N webhook URL bulunamadı, gönderim atlanıyor.")
        return False
    
    try:
        auth = None
        if N8N_AUTH_TYPE == "basic" and N8N_USER and N8N_PASS:
            auth = (N8N_USER, N8N_PASS)
        
        phone_e164 = ensure_e164(customer.get("contact", ""))
        
        payload = {
            "name": customer.get("name", ""),
            "contact": phone_e164,
            "message": message,
            "is_vip": customer.get("is_vip", False)
        }
        
        headers = {'Content-Type': 'application/json'}
        
        logger.log(f"📤 N8N'e gönderiliyor: {customer['name']}")
        resp = requests.post(
            N8N_WEBHOOK_URL, 
            json=payload, 
            auth=auth, 
            headers=headers,
            timeout=30
        )
        
        if resp.status_code in [200, 201]:
            logger.log(f"✅ N8N'e başarıyla gönderildi: {customer['name']}")
            return True
        else:
            logger.log(f"❌ N8N gönderim hatası ({resp.status_code}): {resp.text[:100]}")
            return False
            
    except Exception as e:
        logger.log(f"❌ N8N gönderim hatası: {e}")
        return False

def run_pipeline_task(status_label, log_widget):
    """Pipeline çalıştırma thread fonksiyonu"""
    logger.text_widget = log_widget
    status_label.config(text="Pipeline çalışıyor...", fg="blue")
    
    try:
        logger.log("🚀 Pipeline başlıyor...")
        
        # 1. Görsel indir
        image = download_image_from_page(PAGE_URL)
        if not image:
            status_label.config(text="Görsel bulunamadı!", fg="red")
            logger.log("❌ Pipeline durduruldu: Görsel bulunamadı")
            return
        
        # 2. OCR işlemi
        logger.log("📝 OCR işlemi başlıyor...")
        raw_text = extract_text_with_ocr(image)
        
        if not raw_text or len(raw_text.strip()) < 50:
            status_label.config(text="OCR sonuç yetersiz!", fg="red")
            logger.log("❌ Pipeline durduruldu: OCR sonuç yetersiz")
            return
        
        # 3. Metin temizleme
        cleaned = clean_ocr_text(raw_text)
        
        # 4. Dosyaya kaydet
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        (OUTPUT_DIR / f"raw_ocr_{timestamp}.txt").write_text(raw_text, encoding="utf-8")
        (OUTPUT_DIR / f"cleaned_ocr_{timestamp}.txt").write_text(cleaned, encoding="utf-8")
        logger.log(f"💾 OCR sonuçları kaydedildi")
        
        # 5. Müşteri eşleştirme
        customers = load_customers()
        matched = match_customers(cleaned, customers)
        
        if not matched:
            status_label.config(text="Eşleşme bulunamadı.", fg="orange")
            logger.log("ℹ️ Eşleşme bulunamadı")
            return
        
        logger.log(f"✅ {len(matched)} müşteri eşleşmesi bulundu")
        
        # 6. Mesaj gönderme
        success_count = 0
        for item in matched:
            cust = item["customer"]
            matches = item["matches"]
            is_vip = cust.get("is_vip", False)
            
            mesaj = build_message(cust, matches, is_vip)
            logger.log(f"✉️ Mesaj hazır: {cust['name']} ({len(matches)} eşleşme)")
            
            # N8N'e gönder
            if send_to_n8n(cust, mesaj):
                success_count += 1
        
        # 7. Sonuç
        status_label.config(text=f"Pipeline tamamlandı! ({success_count}/{len(matched)})", fg="green")
        logger.log(f"🎉 Pipeline tamamlandı! {success_count}/{len(matched)} başarılı")
        
    except Exception as e:
        status_label.config(text="Hata oluştu!", fg="red")
        logger.log(f"❌ Pipeline hatası: {e}")
        import traceback
        logger.log(traceback.format_exc())

class App:
    def __init__(self, root):
        self.root = root
        self.root.title("OCR Pipeline ve Müşteri Yönetimi")
        self.root.geometry("900x700")
        
        # UI stil
        self.root.configure(bg='#f0f0f0')
        self.setup_styles()
        self.create_widgets()
        self.refresh_list()

    def setup_styles(self):
        """Modern UI stilleri"""
        style = ttk.Style()
        style.theme_use('clam')
        
        # Treeview stil
        style.configure("Treeview", 
                       background="white",
                       foreground="black",
                       rowheight=30,
                       fieldbackground="white",
                       font=('Segoe UI', 10))
        style.configure("Treeview.Heading",
                       font=('Segoe UI', 11, 'bold'),
                       background='#007acc',
                       foreground='white',
                       padding=5)
        
        # Buton stilleri
        style.configure("Primary.TButton",
                       font=('Segoe UI', 10, 'bold'),
                       padding=10,
                       background='#28a745',
                       foreground='white')
        style.map("Primary.TButton",
                 background=[('active', '#218838')])
        
        style.configure("Danger.TButton",
                       font=('Segoe UI', 10, 'bold'),
                       padding=10,
                       background='#dc3545',
                       foreground='white')
        style.map("Danger.TButton",
                 background=[('active', '#c82333')])
        
        style.configure("Info.TButton",
                       font=('Segoe UI', 10, 'bold'),
                       padding=10,
                       background='#007acc',
                       foreground='white')
        style.map("Info.TButton",
                 background=[('active', '#0069d9')])

    def create_widgets(self):
        # Ana frame
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(1, weight=1)
        
        # Başlık
        title_label = tk.Label(main_frame, 
                              text="📰 OCR Pipeline & Müşteri Yönetimi",
                              font=('Segoe UI', 16, 'bold'),
                              bg='#f0f0f0',
                              fg='#333')
        title_label.grid(row=0, column=0, pady=(0, 15), sticky=tk.W)
        
        # Müşteri listesi frame
        list_frame = ttk.LabelFrame(main_frame, text="📋 Müşteri Listesi", padding="10")
        list_frame.grid(row=1, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(0, 10))
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)
        
        # Treeview
        self.tree = ttk.Treeview(list_frame, 
                                columns=("name", "contact", "vip", "keywords_count"),
                                show="headings",
                                height=10)
        
        self.tree.heading("name", text="Ad Soyad")
        self.tree.heading("contact", text="Telefon")
        self.tree.heading("vip", text="VIP")
        self.tree.heading("keywords_count", text="Anahtar Kelimeler")
        
        self.tree.column("name", width=250)
        self.tree.column("contact", width=150)
        self.tree.column("vip", width=60, anchor=tk.CENTER)
        self.tree.column("keywords_count", width=120, anchor=tk.CENTER)
        
        # Scrollbar
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        
        self.tree.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        
        list_frame.rowconfigure(0, weight=1)
        list_frame.columnconfigure(0, weight=1)
        
        # Butonlar frame
        btn_frame = ttk.Frame(main_frame)
        btn_frame.grid(row=2, column=0, pady=10)
        
        self.add_btn = ttk.Button(btn_frame, 
                                 text="➕ Yeni Müşteri",
                                 style="Primary.TButton",
                                 command=self.add_customer)
        self.add_btn.grid(row=0, column=0, padx=5)
        
        self.edit_btn = ttk.Button(btn_frame,
                                  text="✏️ Düzenle",
                                  style="Info.TButton",
                                  command=self.edit_customer)
        self.edit_btn.grid(row=0, column=1, padx=5)
        
        self.del_btn = ttk.Button(btn_frame,
                                 text="🗑️ Sil",
                                 style="Danger.TButton",
                                 command=self.delete_customer)
        self.del_btn.grid(row=0, column=2, padx=5)
        
        self.run_btn = ttk.Button(btn_frame,
                                 text="🚀 Pipeline Çalıştır",
                                 style="Info.TButton",
                                 command=self.run_pipeline)
        self.run_btn.grid(row=0, column=3, padx=5)
        
        # Log frame
        log_frame = ttk.LabelFrame(main_frame, text="📝 Log", padding="10")
        log_frame.grid(row=3, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(10, 0))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        
        self.log_text = scrolledtext.ScrolledText(log_frame,
                                                 height=8,
                                                 font=('Consolas', 9),
                                                 bg='#f8f9fa',
                                                 fg='#212529')
        self.log_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Status bar
        self.status_label = tk.Label(main_frame,
                                    text="Durum: Hazır",
                                    font=('Segoe UI', 10),
                                    bg='#f0f0f0',
                                    fg='#28a745',
                                    bd=1,
                                    relief=tk.SUNKEN,
                                    anchor=tk.W)
        self.status_label.grid(row=4, column=0, sticky=(tk.W, tk.E), pady=(10, 0))

    def refresh_list(self):
        """Müşteri listesini yenile"""
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        self.customers = load_customers()
        
        for customer in self.customers:
            vip_text = "✅" if customer.get("is_vip", False) else "❌"
            keywords_count = len(customer.get("keywords", []))
            
            self.tree.insert("", 
                           tk.END, 
                           iid=str(customer["id"]),
                           values=(customer["name"],
                                  customer.get("contact", ""),
                                  vip_text,
                                  f"{keywords_count} kelime"))

    def add_customer(self):
        """Yeni müşteri ekle"""
        dialog = CustomerDialog(self.root, "Yeni Müşteri")
        self.root.wait_window(dialog.top)
        
        if dialog.result:
            new_customer = dialog.result
            # ID ata
            max_id = max([c["id"] for c in self.customers], default=0)
            new_customer["id"] = max_id + 1
            
            self.customers.append(new_customer)
            save_customers(self.customers)
            self.refresh_list()
            logger.log(f"✅ Yeni müşteri eklendi: {new_customer['name']}")

    def edit_customer(self):
        """Müşteri düzenle"""
        selected = self.tree.focus()
        if not selected:
            messagebox.showwarning("Uyarı", "Lütfen düzenlemek için bir müşteri seçin!")
            return
        
        customer_id = int(selected)
        customer = next((c for c in self.customers if c["id"] == customer_id), None)
        
        if customer:
            dialog = CustomerDialog(self.root, "Müşteri Düzenle", customer)
            self.root.wait_window(dialog.top)
            
            if dialog.result:
                # Müşteriyi güncelle
                idx = next(i for i, c in enumerate(self.customers) if c["id"] == customer_id)
                self.customers[idx] = dialog.result
                save_customers(self.customers)
                self.refresh_list()
                logger.log(f"✏️ Müşteri güncellendi: {dialog.result['name']}")

    def delete_customer(self):
        """Müşteri sil"""
        selected = self.tree.focus()
        if not selected:
            messagebox.showwarning("Uyarı", "Lütfen silmek için bir müşteri seçin!")
            return
        
        customer_name = self.tree.item(selected)["values"][0]
        
        confirm = messagebox.askyesno("Onay",
                                     f"'{customer_name}' müşterisini silmek istiyor musunuz?",
                                     icon='warning')
        if not confirm:
            return
        
        # Müşteriyi sil
        self.customers = [c for c in self.customers if str(c["id"]) != selected]
        save_customers(self.customers)
        self.refresh_list()
        logger.log(f"🗑️ Müşteri silindi: {customer_name}")

    def run_pipeline(self):
        """Pipeline'ı thread'de çalıştır"""
        self.status_label.config(text="Pipeline başlatılıyor...", fg="blue")
        self.log_text.delete(1.0, tk.END)  # Log'u temizle
        
        thread = threading.Thread(
            target=run_pipeline_task,
            args=(self.status_label, self.log_text),
            daemon=True
        )
        thread.start()

class CustomerDialog:
    """Müşteri ekleme/düzenleme dialogu"""
    def __init__(self, parent, title, customer=None):
        self.result = None
        self.top = tk.Toplevel(parent)
        self.top.title(title)
        self.top.geometry("400x500")
        self.top.resizable(False, False)
        self.top.grab_set()
        
        # Default değerler
        if customer:
            name = customer.get("name", "")
            contact = customer.get("contact", "")
            keywords = ", ".join(customer.get("keywords", []))
            is_vip = customer.get("is_vip", False)
            customer_id = customer.get("id", 0)
        else:
            name = contact = keywords = ""
            is_vip = False
            customer_id = 0
        
        # Widget'lar
        ttk.Label(self.top, text="Ad Soyad:", font=('Segoe UI', 10)).pack(pady=(10, 5))
        self.name_entry = ttk.Entry(self.top, font=('Segoe UI', 10))
        self.name_entry.pack(pady=(0, 10), padx=20, fill=tk.X)
        self.name_entry.insert(0, name)
        
        ttk.Label(self.top, text="Telefon:", font=('Segoe UI', 10)).pack(pady=(5, 5))
        self.contact_entry = ttk.Entry(self.top, font=('Segoe UI', 10))
        self.contact_entry.pack(pady=(0, 10), padx=20, fill=tk.X)
        self.contact_entry.insert(0, contact)
        
        ttk.Label(self.top, text="Anahtar Kelimeler (virgülle ayırın):", font=('Segoe UI', 10)).pack(pady=(5, 5))
        self.keywords_text = scrolledtext.ScrolledText(self.top, height=6, font=('Segoe UI', 10))
        self.keywords_text.pack(pady=(0, 10), padx=20, fill=tk.X)
        self.keywords_text.insert(1.0, keywords)
        
        self.vip_var = tk.BooleanVar(value=is_vip)
        self.vip_check = ttk.Checkbutton(self.top, 
                                        text="VIP Müşteri",
                                        variable=self.vip_var)
        self.vip_check.pack(pady=(5, 20))
        
        # Butonlar
        btn_frame = ttk.Frame(self.top)
        btn_frame.pack(pady=(0, 10))
        
        ttk.Button(btn_frame, 
                  text="Kaydet",
                  style="Primary.TButton",
                  command=self.save).grid(row=0, column=0, padx=5)
        
        ttk.Button(btn_frame,
                  text="İptal",
                  command=self.top.destroy).grid(row=0, column=1, padx=5)
        
        self.top.bind('<Return>', lambda e: self.save())
        self.top.bind('<Escape>', lambda e: self.top.destroy())
    
    def save(self):
        """Müşteriyi kaydet"""
        name = self.name_entry.get().strip()
        contact = self.contact_entry.get().strip()
        keywords_text = self.keywords_text.get(1.0, tk.END).strip()
        
        if not name:
            messagebox.showerror("Hata", "Ad soyad alanı boş olamaz!")
            return
        
        keywords = [k.strip() for k in keywords_text.split(",") if k.strip()]
        
        self.result = {
            "name": name,
            "contact": contact,
            "keywords": keywords,
            "is_vip": self.vip_var.get()
        }
        
        self.top.destroy()

if __name__ == "__main__":
    # Log widget'ı başlat
    logger = PipelineLogger()
    
    # GUI'yi başlat
    root = tk.Tk()
    app = App(root)
    
    # Pencereyi ortala
    root.update_idletasks()
    width = root.winfo_width()
    height = root.winfo_height()
    x = (root.winfo_screenwidth() // 2) - (width // 2)
    y = (root.winfo_screenheight() // 2) - (height // 2)
    root.geometry(f'{width}x{height}+{x}+{y}')
    
    root.mainloop()