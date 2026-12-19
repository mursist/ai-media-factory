# Mac / n8n / Google Flow

## Kapsam
Mevcut dört YouTube kanalı ve yerel PostgreSQL korunur. n8n 3.6.8 ayrı Docker Compose projesinde, yalnızca 127.0.0.1:5678 üzerinde çalışır. Mevcut fabrika Mac üzerinde 127.0.0.1:8000. n8n yalnızca dar kapsamlı zamanlama uç noktasına erişir. Her 15 dakikada bir kontrol, aynı kanalda aktif üretim varsa yeni iş yok. Günlük limit panelden 1–2, başlangıçta kapalı. n8n Cloud gerekmez.

Google Flow kredilerini kullanacak doğrulanmış resmi API yok. Flow'da promptu çalıştırmak ve MP4'ü teslim etmek kullanıcı/izinli bilgisayar kullanım adımıdır; Google oturumu, çerezleri veya şifreleri otomasyona verilmez. Bu ilk sürüm otomatik Flow üretimi, Kling API veya 3.000 TL toplam sert harcama sınırı sağlamaz. Yeni ücretli video sağlayıcıları kapalı tutulur. Groq/YouTube API kullanımının kendi kotaları ve olası ücretleri vardır.

## Kurulum
1. Docker Desktop (Apple Silicon) kurulu ve çalışır olmalıdır. Eski fabrika açık ise Ctrl+C ile normal şekilde durdurun.
2. Mevcut proje dizininde değişikliklerinizi kontrol edin. Geliştirme dalını inceleyip testler yeşil olduktan sonra kullanın. Yerel değişiklikleri silmeyin.
3. Mevcut .venv, .env ve yerel PostgreSQL çalışır durumda olmalıdır.
4. `.venv/bin/python tools/mac_n8n.py start`
5. http://localhost:5678 adresinde bir defa yerel n8n sahibi oluşturun.
6. İkinci terminalde aynı proje dizininde `.venv/bin/python tools/mac_n8n.py connect`. Kurulum dar kapsamlı rastgele bir token oluşturur, n8n credential store'a aktarır ve workflow'u taslak olarak içe alır. Mac'teki .env yedeği yalnızca ev dizininde saklanır. Hiçbir şifreyi sohbete veya GitHub'a göndermeyin.
7. n8n'de Mursist Studios | 4 channel planner iş akışını açın. Manual test çalıştırın; paused=true ve queued=0 beklenir. Test başarılıysa Publish. Bağlantı başarısızsa Docker Desktop / host.docker.internal erişimini inceleyin; PostgreSQL veya yönetim portunu ağda açmayın.

## İlk üretim
- http://localhost:8000/command-center adresini açın; Dört kanalı planla. Bu adım mevcut YouTube Data ve Groq bağlantılarını kullanır.
- http://localhost:8000/flow-inbox ekranında her sahne için prompt ve MP4 alanı görünür. Flow'da mevcut kredilerle, dikey 9:16, tek klip üretin. Ek kredi satın almayın. İndirilen doğru MP4'ü ilgili sahneye ekleyin; 4.5–12 saniye ve teknik kontrol uygulanır. Her sahne için açık içerik/hak kontrolü gerekir.
- Dört sahne teslim edilince mevcut montaj kuyruğu devralır. İlk çalıştırmada otomatik montaj kapalıdır; montaj onayı verin. Panelden açılabilir.
- Ön izleme, kalite raporu ve özgünlük kontrolü sonrası mevcut YouTube özel yükleme akışını kullanın. İlk kurulum özel yükleme ve herkese açık yayın yetkisini devreye almaz.
- Önceki OAuth tokenları korunur. Gerekirse fabrika durdurulduktan sonra mevcut tools/mac_connect_youtube.py ile yerel OAuth doğrulaması yapılır. --publish kullanmayın. Özel yükleme ve YouTube Studio'dan herkese açık yayın ayrıca kontrol edilir.
- İlk dört pilot sonrası n8n zamanlaması ve günlük otomatik montaj ayarını açın. Mac uykudayken/kapalıyken yerel işler durur; Docker ve fabrika çalışmalıdır.

## Kabul testleri
CI sentetik veri kullanır. Gerçek Flow, Google hesabı, OAuth, Docker Desktop Mac bağlantısı ve gerçek YouTube yüklemesi ayrıca test edilmelidir. Gelir garantisi yoktur. Flow üretimini otomatikleştiren doğrulanmış resmi entegrasyon bulunmadıkça manuel teslim aşaması kalır.
