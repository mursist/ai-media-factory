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

## 8. v0.6 — araştırma, altyazı ve sosyal medya

YouTube Data API anahtarını .env içindeki YOUTUBE_DATA_API_KEY alanına koyun ve API kısıtını YouTube Data API v3 olarak belirleyin. Panelde içerik seçip araştırma alabilirsiniz. Son 30 günün örnekleminde görüntülenme, yayın tarihi ve günlük ortalama gösterilir; bu gerçek zamanlı trend ölçümü veya tüm pazar sıralaması değildir. Ajanlar kaydedilen araştırma verisini taslaklarında kullanır.

İzinli ses dosyasından zaman damgalı altyazı üretimi:
```powershell
docker compose --profile tools run --rm editor python /app/captions.py voice.wav captions.srt --language en
```
Ses Groq'a gönderilir; kullanıcı kotasına tabidir. Sessiz videoda altyazı üretmeyin. Çıktıyı kontrol edin.

media/production.json örneği:
```json
{"reviewed":true,"clips":["clip1.mp4","clip2.mp4"],"narration":"narration.txt","transcribe":true,"output_dir":"finished-001"}
```
```powershell
docker compose --profile tools run --rm editor python /app/production.py production.json
```
Montajdan önce anlatım süresini sahne toplamına uygun hazırlayın. Çıktıyı mutlaka izleyin; otomatik yayın yoktur. Seslendirme eSpeak ile yapılır.

Higgsfield: tools/scene_batch.py ile 1–5 sahnenin fiyatını toplu sorgulayın. Örnek plan: {"reviewed":true,"max_credits":70,"scenes":[{"model":"seedance_2_5","duration":5,"prompt":"Reviewed original scene"}]}. Model ID ve maliyet JSON şeması kurulu CLI ile doğrulanmalıdır. quote, submit ve status komutlarında --plan ve --journal kullanılır. Submit için HIGGSFIELD_ALLOW_SUBMIT=true ve açık APPROVE gerekir. Fiyat artarsa durur; belirsiz işlem otomatik yeniden gönderilmez. Limit ön kontrol niteliğindedir, global sağlayıcı harcama garantisi değildir. Klipler indirildikten ve incelendikten sonra production manifestine eklenir.

Instagram: profesyonel hesap ve Meta uygulaması, Instagram Login erişim tokenı ile içerik yayın izni gerekir. INSTAGRAM_ACCESS_TOKEN ve INSTAGRAM_GRAPH_VERSION değerlerini yerel ortamda tanımlayın. Instagram tarafından erişilebilir HTTPS MP4 URL'si gerekir. Manifest reviewed:true, account_id, video_url, caption içerir. tools/social_publish.py instagram prepare --manifest ... --journal ... komutu henüz yayınlanmamış container oluşturur. status işlemi hazır olmasını doğrular. publish ayrı komuttur, INSTAGRAM_ALLOW_PUBLISH=true ve APPROVE gerektirir. Sentetik medya ve diğer açıklamaları platformda ayrıca doğrulayın.

TikTok: Content Posting API, video.upload ve user.info.basic izinleriyle kullanıcı onayı gerekir. TIKTOK_ACCESS_TOKEN yerel ortamda saklanır. Manifest reviewed:true, account_id (open_id), video (yerel MP4) içerir. tools/social_publish.py tiktok prepare --manifest ... --journal ... ile 64 MB'a kadar video inbox'a yüklenir; paylaşım TikTok uygulamasında tamamlanır. status ile işlem durumu sorgulanır. Direct Post yoktur. Canlı API onayları henüz doğrulanmadı.

## 9. Uzak sunucu
Docker Compose yapısı Linux'a taşınabilir. Sunucuyu kullanıcı hesabı üzerinden sağlayın; güvenlik grubu yalnız gerekli SSH ve HTTPS erişimini açmalı, 8000 ve 5432 dışarı açılmamalıdır. .env dosyasını sunucuya güvenli biçimde oluşturun. docker compose up --build -d ile yerel arayüz başlatılır; HTTPS reverse proxy ve alan adı ayrı yapılandırılmalıdır. CLI ve OAuth için hesap sahibinin yetkilendirmesi gerekir. PC kurulumu tek başına bulut hizmeti sağlamaz. Gerçek sunucu, alan adı, yedekleme ve oturum sürekliliği henüz test edilmedi.

## 10. v0.7 — birleşik yerel panel

- Komuta merkezinde günlük otomatik metin taslağını açıp 1–4 içerik/gün sınırı koyabilirsiniz. Varsayılan kapalıdır. Groq anahtarı ve worker açık olmalı, ana kuyruk duraklatılmamış olmalıdır. Planlayıcı mevcut fikirlerden seçer; kanallar arasında otomatik çalıştırma sayısına göre dengeler. Her gün en fazla belirlenen sayıda yeni zincir, aynı anda en fazla bir otomatik zincir başlar. Fikirler tükenince yeni fikirleri kullanıcı ekler. Günlük limit, mevcut manuel görevleri veya Groq faturalarını sınırlamaz.
- Taslak ihracı JSON olarak yapılır; üretim talimatları ve metinler otomatik olarak onaylanmış sayılmaz.
- Video üretim merkezine media klasörünün göreli klip yollarını, gerekiyorsa anlatımı girin. Kaynakları kontrol ettikten sonra montaj kuyruğuna ekleyin. Ana kuyruk açıkken renderer çalışır; 1.5 CPU eşdeğeri ile sınırlandırılır. Altyazı seçeneği Groq'a ses gönderir. Hazır video indirilebilir ve izlendikten sonra onaylanabilir. Onay anında dosya özeti doğrulanır; onay yayın anlamına gelmez. Ücretli Higgsfield sahne üretimi ve sosyal medya bağlantıları hâlâ ayrı onaylı araçlardır.
- Yerel media klasörünü sadece güvenilen kaynaklarla doldurun. Windows Docker Desktop'ta klasör paylaşımı/yazma yetkisini doğrulayın. Linux'ta renderer kullanıcısının yazabileceği bir sahiplik/ACL ayarlayın; genel yazma izni vermeyin. Medya dosyaları özel kalmalıdır.
- check-windows.ps1 temel programları ve uygulama sağlığını kontrol eder. start-windows.ps1 mevcut veritabanını ve ayarları koruyarak servisleri başlatır. İsterseniz enable-windows-autostart.ps1 ile oturum açıldığında başlatma görevini kaydedebilirsiniz. Docker Desktop'ın oturumla başlatılması ve uyku ayarı ayrıca kullanıcı tarafından yapılmalıdır. Oturum açılmadan başlatma veya otomatik Windows login yoktur.
- Ana kuyruğu durdurmak yeni metin ve montaj görevlerini durdurur; devam eden işler hemen kesilmez. Ücretli CLI ve sosyal medya komutları bu ana kuyruktan bağımsızdır.
- Üretim zincirinin dış servislerle tam otomatik hale gelmesi, gerçek CLI/OAuth kabul testleri, hesap açılışı ve telefon erişimi (güvenli özel ağ) kurulumda ayrıca yapılmalıdır. Public port açmayın.

## 11. 32 GB RAM / 1 TB Windows masaüstü kurulumu

Kişisel Windows hesabı ile çalıştırın. Docker Desktop güncel desteklenen Windows ve WSL 2 gerektirir. Önce winver ve wsl --version ile kontrol edin; BIOS sanallaştırması açık olmalıdır. Gerekirse yönetici PowerShell ile WSL kurulumu/güncellemesi ve Windows yeniden başlatması yapın. Windows güncellemeleri mevcut uygulamalara etkileri değerlendirilerek kullanıcı tarafından yapılmalıdır.

Winget paketleri: Git.Git, Python.Python.3.12, OpenJS.NodeJS.LTS, Docker.DockerDesktop. Kurulumdan sonra yeni PowerShell açın ve Docker Desktop'ı başlatıp ilk kullanım ekranlarını tamamlayın.

```powershell
$root = Join-Path $env:LOCALAPPDATA 'AI-Media-Factory'
if (-not (Test-Path $root)) { git clone https://github.com/mursist/ai-media-factory.git $root; if ($LASTEXITCODE -ne 0) { throw 'Clone failed' } }
Set-Location $root
git remote -v
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\install-desktop.ps1 -AutoStart
```

Bu yol OneDrive ile eşitlenen masaüstüne .env ve özel medya yazma riskini azaltır. Masaüstüne sadece yerel panel kısayolu oluşturulur. Var olan klasör veya .env otomatik silinmez. Mevcut klon güncellenecekse önce git status ve yedek alın, sonra git pull --ff-only. Kurulumda Groq anahtarını yalnızca yerel gizli giriş alanına yazın. GitHub Actions secret değeri bilgisayara otomatik kopyalanmaz. Docker Desktop ayarlarında oturum açılışında başlatma özelliğini açın. Güç ayarları kullanıcı kontrolündedir; uyku modunda hizmet durur.

Varsayılan Compose sınırları: db 1 GiB / 0.75 CPU, app ve worker ayrı ayrı 768 MiB / 0.75 CPU, renderer 3 GiB / 1.5 CPU. Ana servisler toplam 5.5 GiB limit; WSL ve Docker ek yükü dahil değildir. İsteğe bağlı editor ve telegram ek kaynak kullanır. 40 GB boş alan alt sınır önerisidir; medya büyüklüğünü takip edin. Hiçbir WSL global ayarı otomatik değiştirilmez.

Yerel panel http://127.0.0.1:8000 . İlk kurulumda ekranda verilen admin parolası .env dosyasında kalır. Tüm harcama ve dış yayın özellikleri kapalıdır. Önce ücretsiz temel test ve hesap doğrulamaları; ücretli üretim için ayrı onay gerekir.

## 12. v0.8 — PC kontrol modu

Telegram zorunlu değildir. Normal kurulumda telegram profili başlatılmaz. Yönetim panelinde hata, inceleme bekleyen video ve belirsiz sağlayıcı işlemleri sayılır. PC üzerinden inceleme ve onay verilir. Docker servisini durdurmak host köprüsünü kapatmaz; köprü panel erişimi olmadan işlem alamaz.

Higgsfield: Windows'ta CLI hesabını doğruladıktan sonra .env dosyasına HIGGSFIELD_BRIDGE_ENABLED=true ekleyin. Köprü install-desktop.ps1 ve start-windows.ps1 ile başlar. Panelden günlük/aylık limitleri belirleyin (varsayılan 0), prompt ve süre girip fiyat sorgulayın. 30 dakika içinde fiyatı onaylayın. Ana kuyruk açık olmalıdır. Rezervasyonlar Istanbul tarihine göre tutulur; belirsiz harcamalar da limit içinde sayılır. Köprü tekrar fiyat sorgular; artışta durur. Sağlayıcı fiyatı son anda değişebilir; limit yerel ön kontrol olup sağlayıcı garantisi değildir. CLI komutları, model kimlikleri, JSON yanıt şemaları ve izinli medya CDN adresi gerçek hesapla doğrulanana kadar köprüyü açmayın. Bilinmeyen şema veya CDN durumunda işlem durur. Harici CLI işlemleri bu bütçe dışında kalır. Tek sahne indirildiğinde yerel montaj kuyruğuna alınır; birden fazla sahnenin otomatik birleştirilmesi henüz ayrı işlemdir.

Montaj: yerel ses varsayılan; İngilizce ve 200 karaktere kadar Groq Orpheus Hannah/Troy seçilebilir. Kota/ücret olasılığı vardır; canlı model testi gerekir. Kapak, videonun ilk gerçek karesinden üretilir. Profesyonel tasarım veya ayrı görsel üretimi değildir.

YouTube: her gerçek kanal için önce OAuth yetkilendirmesini yapın. .env içinde YOUTUBE_TOKEN_DIR ile özel token klasörünü tanımlayın; YOUTUBE_BRIDGE_ENABLED=true yalnız doğrulama sonrası. Panelde onaylanan videoyu doğru UC kanal kimliği, başlık, izleyici ve sentetik medya beyanıyla gizli yükleme kuyruğuna alabilirsiniz. Köprü hesap ve dosya özetini tekrar doğrular. Herkese açık yayın YouTube Studio'da kullanıcı tarafından yapılır. Instagram/TikTok ayrı araçlar; gerçek yetkilendirme ve canlı testleri gerekir. Günlük kendi video ölçümleri panelde görünür; yakın tarihli herkese açık ölçümler strateji ajanlarına bağlam sağlar, otomatik başarı garantisi değildir.

Otomatik başlatma seçildiyse 03:00 günlük DB yedek görevi de kaydedilir. Windows oturumu ve Docker gereklidir. Medya ve özel token dosyaları ayrı yedeklenir; eski yedekler otomatik silinmez. Yeniden yükleme testi gerekir. Telegram istenirse daha sonra isteğe bağlı etkinleştirilebilir; şu anda etkinleştirmeyin. Her ücretli işlem ve dış yükleme ayrı kullanıcı onayı gerektirir.
