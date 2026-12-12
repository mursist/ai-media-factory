# AI Media Factory — Windows kurulum ve entegrasyon rehberi

## 1. Kurulum
Docker Desktop ve Git'i resmi kaynaklardan kurun. Projeyi kendi klasörünüze klonlayın. Mevcut kurulumunuz varsa yedekleyin; mevcut .env dosyasını silmeyin. PowerShell:

```powershell
git clone https://github.com/mursist/ai-media-factory.git
cd ai-media-factory
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\setup-windows.ps1
```

Kurulum yerel admin parolası oluşturur, Groq anahtarı istenirse .env içinde saklanır. Bu dosyayı paylaşmayın. Panel http://localhost:8000 adresindedir. Dört profil ve 20 fikir otomatik eklenir; başlangıçta kuyruk duraklatılmıştır. Gerçek YouTube kanalı oluşturmaz. Yeni video veya yayın başlatmaz.

## 2. Kanal açılışı ve OAuth
https://www.youtube.com/channel_switcher üzerinden dört kanalı açın, marka dosyalarını yükleyin. Çocuk kanalının izleyici ayarını doğru belirleyin. Her kanalın UC... kimliğini kaydedin. Google Cloud'da YouTube Data API v3 ve YouTube Analytics API'yi etkinleştirin; Desktop OAuth istemcisi oluşturun. Dosyayı repo dışındaki özel bir klasörde saklayın, test kullanıcılarını ve consent ekranını yapılandırın.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r tools/requirements.txt
.\.venv\Scripts\python tools/youtube_channel.py authorize --channel-id UC... --client C:\private\client_secrets.json --secret-dir C:\private\youtube-tokens
```

Her kanal için ayrı onay verin. Doğru kanal kimliği API üzerinden doğrulanmadan yükleme yapılmaz. Aynı parametrelerle authorize yerine stats kullanarak istatistikleri sorgulayabilirsiniz. Gelir yoksa veya yetki eksikse rapor boş olabilir. OAuth test modu ve onay süreçleri nedeniyle yeniden yetkilendirme gerekebilir.

Yükleme için ayrı JSON manifestinde channel_id, video, title, description, made_for_kids ve synthetic_media (son ikisi boolean) belirtin. private-upload komutuna --manifest ve yeni bir --journal yolu ekleyin. Video sadece gizli olarak yüklenir; APPROVE yazılması gerekir. Belirsiz sonuçta tekrar yüklemeyin, Studio'dan kontrol edin. Yayına alma Studio'da ayrıca yapılır.

## 3. Telegram (isteğe bağlı)
BotFather ile kişisel bot oluşturun; kullanıcı ID'nizi güvenilir şekilde doğrulayın. .env dosyasına TELEGRAM_BOT_TOKEN ve TELEGRAM_OWNER_ID yazın. Sonra:
```powershell
docker compose --profile telegram up -d telegram
```
Özel mesajda /status ve /pause komutları çalışır. Bot harcama, yayın veya kuyruk açma yetkisine sahip değildir. Birden fazla poller çalıştırmayın.

## 4. Yerel video ve ses
media klasörüne izinli ve gözden geçirilmiş klipler, altyazı ve gerekiyorsa ses ekleyin. Aşağıdaki örnek dosya adlarını mevcut dosyalarınıza göre düzenleyin. media/manifest.json:

```json
{"clips":["clip1.mp4","clip2.mp4"],"output":"final.mp4","voice":"voice.wav","captions":"captions.srt"}
```

```powershell
docker compose --profile tools run --rm editor python /app/voice.py narration.txt voice.wav --language en-us
docker compose --profile tools run --rm editor python /app/media.py --manifest manifest.json
```

eSpeak bir taslak sesi üretir. Montaj kliplerin mevcut seslerini kaldırır; voice isteğe bağlıdır. Altyazı zamanlamasını önceden gözden geçirin. Mevcut çıktı üzerine yazılmaz. Sahne üretimi ve otomatik altyazı zamanlama henüz ayrı süreçlerdir.

## 5. Higgsfield
Resmi CLI'yı kurun: npm install -g @higgsfield/cli (Node.js gerekir). higgsfield auth login ile sahibi olarak tarayıcıda yetkilendirin, higgsfield account status ile çalışma alanını doğrulayın. Tokenlar repo dışında kalmalıdır.

```powershell
python tools/higgsfield_bridge.py quote --prompt-file media/prompt.txt --journal media/pilot.journal.json
```

Quote harcama yapmaz. Canlı maliyet şemasını ve fiyatı doğrulayın. Submit varsayılan kapalı; sahibi HIGGSFIELD_ALLOW_SUBMIT=true ayarlamalı, --max-credits ile üst sınır belirtmeli ve APPROVE yazmalıdır. Fiyat değişimi olasılığı vardır; bu sınır yalnızca preflight kontrolüdür, sağlayıcı garantisi değildir. Bilinmeyen maliyet şeması üretimi engeller. Aynı journal ile tekrar gönderim engellenir. Belirsiz sonuçta CLI generate list ile kontrol edin. Gerçek üretim tetikleyicisini otomatik kuyruğa bağlamayın; günlük bütçe ve hesap oturumu sürekliliği henüz test edilmedi.

## 6. Yedekleme
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\backup-windows.ps1 ile veritabanı yedeği alın. Medya dosyaları ve özel yapılandırmaları ayrı, güvenli yedekleyin. Yedeklerin geri yükleme testi yapılmalıdır.

## 7. Kalan canlı kabul testleri
- Kanal açılışı, doğru OAuth hesapları, çocuk içerikleri ve sentetik medya beyanı.
- Telegram özel bot komutları.
- CLI kimlik doğrulaması ve fiyat şeması.
- FFmpeg çıktısının içerik ve ses kalitesi.
- Gizli YouTube yükleme ve rapor erişimi.
- Instagram/TikTok resmi API onayları ve entegrasyonu (henüz uygulanmadı).
- 7/24 uzak sunucu, HTTPS ve güvenli sır yönetimi. PC kurulumu tek başına sürekli bulut çalışması değildir.
- Yayın kararı, içerik hakları ve ücretli üretim her zaman kullanıcı kontrolünde kalır.

Referanslar: https://github.com/higgsfield-ai/cli ; https://core.telegram.org/bots/api ; https://developers.google.com/youtube/data/guides/uploading_a_video ; https://developers.google.com/youtube/analytics/reference/reports/query
