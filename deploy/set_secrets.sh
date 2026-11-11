#!/bin/bash
# Sunucudaki .env dosyasını hazırlar. API anahtarları burada elle yapıştırılır:
# ekranda görünmez, komut satırına, Git'e ya da sohbete yazılmaz.
# Veritabanı şifresi ve oturum anahtarı ilk çalıştırmada rastgele üretilir.
set -euo pipefail
ENV_FILE=/opt/onenotes/app/.env

touch "$ENV_FILE"
chmod 600 "$ENV_FILE"

has() { grep -q "^$1=." "$ENV_FILE"; }
put() {  # put KEY VALUE  (eski satırı silip yenisini ekler)
  local tmp; tmp=$(mktemp)
  grep -v "^$1=" "$ENV_FILE" > "$tmp" || true
  printf '%s=%s\n' "$1" "$2" >> "$tmp"
  cat "$tmp" > "$ENV_FILE"; rm -f "$tmp"
}

has POSTGRES_PASSWORD || put POSTGRES_PASSWORD "$(openssl rand -hex 24)"
has SESSION_SECRET || put SESSION_SECRET "$(openssl rand -hex 32)"
# --generate-only: yalnız rastgele değerleri üret, anahtar sorma.
[ "${1:-}" = "--generate-only" ] && { echo ".env hazır (anahtarlar sonra girilecek)."; exit 0; }

ask() {  # ask KEY ETIKET DOGRULAMA_FONKSIYONU
  local key=$1 label=$2 check=$3 value code
  if has "$key"; then
    read -rp "$label zaten kayıtlı. Değiştirmek ister misin? (e/H) " ans
    [[ "$ans" =~ ^[eE]$ ]] || return 0
  fi
  while true; do
    read -rsp "$label yapıştır ve Enter'a bas (ekranda görünmez): " value; echo
    value=$(printf '%s' "$value" | tr -d '[:space:]')
    [ -n "$value" ] || { echo "  Boş geldi, tekrar dene."; continue; }
    code=$($check "$value")
    if [ "$code" = 200 ]; then
      put "$key" "$value"; echo "  Tamam: $label çalışıyor ve kaydedildi."; return 0
    fi
    echo "  Bu anahtar çalışmadı (sağlayıcı cevabı: $code). Tekrar dene."
  done
}

check_openai() {
  printf 'Authorization: Bearer %s\n' "$1" |
    curl -s -m 15 -o /dev/null -w '%{http_code}' -H @- https://api.openai.com/v1/models
}
check_gemini() {
  printf 'x-goog-api-key: %s\n' "$1" |
    curl -s -m 15 -o /dev/null -w '%{http_code}' -H @- \
      https://generativelanguage.googleapis.com/v1beta/models
}

ask OPENAI_API_KEY "OpenAI API anahtarını" check_openai
ask GEMINI_API_KEY "Gemini API anahtarını" check_gemini

echo
echo "Kayıtlı ayarlar (değerler gösterilmez):"
cut -d= -f1 "$ENV_FILE" | sed 's/^/  - /'
