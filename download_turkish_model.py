# download_turkish_model.py
import os
import requests
import tarfile
import zipfile
from pathlib import Path

def download_turkish_model():
    """Türkçe PaddleOCR modelini indir ve kur"""
    
    # Güncel model URL'leri
    model_urls = [
        "https://paddleocr.bj.bcebos.com/PP-OCRv4/multilingual/multilingual_PP-OCRv4_rec_infer.tar",
        "https://paddleocr.bj.bcebos.com/PP-OCRv3/multilingual/multilingual_PP-OCRv3_rec_infer.tar",
        "https://paddleocr.bj.bcebos.com/PP-OCRv3/english/english_PP-OCRv3_rec_infer.tar"  # İngilizce fallback
    ]
    
    model_dir = Path.home() / '.paddleocr' / 'rec' / 'multilingual'
    model_dir.mkdir(parents=True, exist_ok=True)
    
    for model_url in model_urls:
        try:
            print(f"📥 Model indiriliyor: {model_url}")
            
            filename = model_url.split('/')[-1]
            model_path = model_dir / filename
            
            # Modeli indir
            response = requests.get(model_url, stream=True, timeout=30)
            response.raise_for_status()
            
            with open(model_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            
            # Modeli çıkar
            print("📦 Model çıkarılıyor...")
            if filename.endswith('.tar'):
                with tarfile.open(model_path, 'r') as tar:
                    tar.extractall(path=model_dir)
            elif filename.endswith('.zip'):
                with zipfile.ZipFile(model_path, 'r') as zip_ref:
                    zip_ref.extractall(model_dir)
            
            # Temizlik
            model_path.unlink()
            
            print(f"✅ Model başarıyla kuruldu: {model_dir}")
            return str(model_dir)
            
        except Exception as e:
            print(f"❌ Model indirme hatası ({model_url}): {e}")
            continue
    
    print("🚨 Tüm model URL'leri başarısız oldu!")
    return None

def setup_paddleocr_direct():
    """PaddleOCR'ı doğrudan multilingual model ile kur"""
    try:
        from paddleocr import PaddleOCR
        
        print("🔄 PaddleOCR multilingual model ile başlatılıyor...")
        
        # Multilingual model otomatik olarak Türkçe'yi destekler
        ocr = PaddleOCR(
            use_angle_cls=True,
            lang='ml',  # Multilingual
            use_gpu=False,
            show_log=False
        )
        
        print("✅ PaddleOCR multilingual başarıyla başlatıldı!")
        return ocr
        
    except Exception as e:
        print(f"❌ PaddleOCR başlatma hatası: {e}")
        return None

if __name__ == "__main__":
    # Önce model indirmeyi dene
    model_path = download_turkish_model()
    
    # PaddleOCR'ı test et
    ocr = setup_paddleocr_direct()
    
    if ocr:
        print("🎉 Türkçe OCR hazır!")
    else:
        print("⚠️ PaddleOCR kurulumunda sorun var, fallback modunda devam edilecek")