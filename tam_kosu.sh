#!/bin/bash
set -u
cd "$(dirname "$0")"
KLASOR="$(pwd)"
SURUM_BEKLENEN="2026-12-06b"

adim() { printf '\n== %s\n' "$1"; }
dur() { printf '\nDURDU: %s\n' "$1"; exit 1; }
uyar() { printf '  UYARI: %s\n' "$1"; }
sor() { local c; read -r -p "  $1 (e/h) " c; [[ "$c" == "e" ]]; }

adim "0) Calisma klasoru: $KLASOR"
if [[ ! -f oturum_gecmisi.json || ! -f ayar_kilidi_kayit.json ]]; then
  uyar "Bu klasorde onceki oturum kapisi (oturum_gecmisi.json) ya da ayar kilidi (ayar_kilidi_kayit.json) kaydi yok."
  uyar "Olcumler bugune kadar ~/Downloads klasorunde yapildi; oturum kapisinin temel olcumu orada."
  sor "Yine de bu klasorde devam edilsin mi?" || dur "dogru klasorde calistirin: cd ~/Downloads && ./tam_kosu.sh"
fi

adim "1) Kurulum dosyalari (KURULUM.sha256 ile tek tek)"
[[ -f KURULUM.sha256 ]] || dur "KURULUM.sha256 yok: kurulum_tam.zip bu klasore acilmamis (unzip -o kurulum_tam.zip)"
eksik=0
while read -r beklenen yol; do
  if [[ ! -f "$yol" ]]; then echo "  EKSIK: $yol"; eksik=1; continue; fi
  gercek=$(shasum -a 256 "$yol" | awk '{print $1}')
  [[ "$gercek" == "$beklenen" ]] || { echo "  FARKLI: $yol"; eksik=1; }
done < KURULUM.sha256
[[ $eksik -eq 0 ]] || dur "kurulum dosyalari eksik ya da farkli; kurulum_tam.zip'i yeniden acin: unzip -o kurulum_tam.zip"
echo "  $(wc -l < KURULUM.sha256 | tr -d ' ') dosya tam ve dogru"
grep -q "SURUM = \"$SURUM_BEKLENEN\"" kosu.py || dur "kosu.py surumu $SURUM_BEKLENEN degil"

adim "2) Olcum araclari"
command -v python3 >/dev/null || dur "python3 bulunamadi"
command -v lms >/dev/null || dur "lms bulunamadi"
PY="$(command -v python3)"
LMS="$(command -v lms)"
"$PY" -c "import sys; assert sys.version_info >= (3, 11), sys.version" || dur "python3 3.11 ya da yenisi olmali"
"$PY" kosu.py --help >/dev/null 2>&1 || dur "kosu.py calismiyor: $PY kosu.py --help"
echo "  python3: $PY ($("$PY" -V 2>&1))"
echo "  lms: $LMS"

adim "3) Puanlama ortami (olcumu ETKILEMEZ; yalniz kosu sonunda puanlama icin)"
if [[ ! -x .venv/bin/python3 ]]; then
  echo "  .venv olusturuluyor"
  "$PY" -m venv .venv || uyar ".venv olusturulamadi"
fi
if [[ -x .venv/bin/python3 ]]; then
  if ! .venv/bin/python3 -c "import yaml, tomlkit, jsonschema, zss" 2>/dev/null; then
    echo "  Python paketleri kuruluyor (paket/requirements.txt)"
    .venv/bin/python3 -m pip install -q -r paket/requirements.txt || uyar "Python paketleri kurulamadi (internet?)"
  fi
fi
if [[ ! -d paket/node_modules ]]; then
  if command -v npm >/dev/null; then
    echo "  TOON/TONL araclari kuruluyor (cd paket && npm ci)"
    (cd paket && npm ci --no-audit --no-fund) || uyar "npm ci basarisiz (internet?)"
  else
    uyar "node/npm yok: TOON/TONL ayristiricilari kurulamadi. Kurmak isterseniz: brew install node, sonra bu betigi yeniden calistirin."
  fi
fi
if .venv/bin/python3 kosu_sonrasi.py --oz-denetim 2>/dev/null; then
  echo "  kosu sonunda Mac'te puanlama yapilacak"
else
  uyar "Puanlayici bu Mac'te calismiyor. Kosu ve arsiv yine yapilir; puanlama arsivden sonra yapilir."
  sor "Puanlama ortami olmadan devam edilsin mi?" || dur "puanlama ortamini kurup yeniden calistirin"
fi

adim "4) macOS otomatik guncelleme"
au=$(defaults read /Library/Preferences/com.apple.SoftwareUpdate AutomaticallyInstallMacOSUpdates 2>/dev/null || echo "?")
if [[ "$au" == "1" ]]; then
  uyar "macOS guncellemeleri otomatik yukleniyor (Sistem Ayarlari > Genel > Yazilim Guncelleme)."
  sor "Kapatmadan devam edilsin mi?" || dur "otomatik guncellemeyi kapatip yeniden calistirin"
else
  echo "  otomatik yukleme: kapali ya da tanimsiz ($au)"
fi

adim "5) Disk"
bos_gb=$(df -g "$KLASOR" | awk 'NR==2 {print $4}')
echo "  bos: ${bos_gb} GB (koşu ~100 GB, arsiv ~10 GB ister)"
[[ "$bos_gb" -ge 120 ]] || { uyar "diskte 120 GB'tan az yer var"; sor "Yine de devam edilsin mi?" || dur "yer acip yeniden calistirin"; }

adim "6) LM Studio sunucusu"
if ! curl -s -m 5 http://localhost:1234/v1/models >/dev/null; then
  echo "  sunucu yanit vermiyor, baslatiliyor"
  "$LMS" server start --port 1234
  sleep 5
  curl -s -m 5 http://localhost:1234/v1/models >/dev/null || dur "LM Studio sunucusu baslamadi (LM Studio uygulamasi acik mi?)"
fi
echo "  sunucu yanit veriyor"

adim "7) Ayar kilidi denetimi"
"$PY" ayar_kilidi.py --denetle || dur "ayar kilidi denetimi gecmedi"

adim "8) Ekran paylasimi (oturum kapisi baglanirken alinir)"
if pgrep -x screensharingd >/dev/null; then
  echo "  ekran paylasimi acik: tamam"
else
  uyar "ekran paylasimi kapali gorunuyor; oturum kapisi ekran paylasimi ACIKKEN alinmali."
  sor "Yine de devam edilsin mi?" || dur "ekran paylasimiyla baglanip yeniden calistirin"
fi

adim "9) sudo yetkisi"
sudo -v || dur "sudo yetkisi alinamadi"

adim "10) Oturum kapisi"
sudo "$PY" oturum_kapisi.py --lms "$LMS" || dur "oturum kapisi gecmedi"

adim "11) Tam kosu (3240 kosu, ~50-55 saat; kesilirse bu betigi yeniden calistirin, kaldigi yerden devam eder)"
mkdir -p kosular
LOG="kosular/tam_konsol_$(date +%Y%m%d_%H%M%S).log"
echo "  konsol kaydi: $LOG"
echo "  ilk kosular ekrana dustukten sonra ekran paylasimindan cikabilirsiniz"
sudo "$PY" -u kosu.py kos --plan plan_tam.json --lms "$LMS" --ekran-paylasimi serbest 2>&1 | tee -a "$LOG"
kod=${PIPESTATUS[0]}

adim "Bitti (cikis kodu $kod)"
if [[ $kod -eq 0 ]]; then
  echo "  Plan tamamlandiysa puanlama, kosu basina JSON, butunluk listesi ve zip'ler kendiliginden yapildi: $KLASOR/arsiv/"
  ls -lh arsiv 2>/dev/null
else
  echo "  Kosu tamamlanmadi. Nedeni yukarida ve $LOG icinde. Ayni betigi yeniden calistirin: ./tam_kosu.sh"
fi
exit $kod
