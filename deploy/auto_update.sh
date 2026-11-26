#!/bin/bash
# Render gibi: GitHub'daki dal değişince sunucuyu kendiliğinden günceller.
#   Canlı: onenotes-autodeploy.timer      -> main dalı
#   Test : onenotes-test-autodeploy.timer -> test dalı (ortam değişkenleriyle)
# Her dakika çalışır (kullanıcı: enes). GitHub'a salt okunur deploy anahtarıyla
# (~/.ssh/github_onenotes) bağlanır.
set -euo pipefail
ROOT=${ONENOTES_ROOT:-/opt/onenotes}
BRANCH=${ONENOTES_BRANCH:-main}
REPO=$ROOT/repo.git
GITHUB=git@github.com:Enesaydnn7/OneNotes.git
DEPLOYED=$ROOT/.deployed
export GIT_SSH_COMMAND="ssh -i $HOME/.ssh/github_onenotes -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=15"

remote=$(git --git-dir="$REPO" ls-remote "$GITHUB" "refs/heads/$BRANCH" | cut -f1)
[ -n "$remote" ] || { echo "GitHub'a ulaşılamadı ya da $BRANCH dalı yok."; exit 1; }
current=$(cat "$DEPLOYED" 2>/dev/null || true)
[ "$remote" = "$current" ] && exit 0

echo "Yeni sürüm bulundu ($BRANCH): ${current:0:7} -> ${remote:0:7}"
# --force: GitHub'da geçmiş yeniden yazılsa da (squash) sunucu onu izler.
git --git-dir="$REPO" fetch -q --force "$GITHUB" "+refs/heads/$BRANCH:refs/heads/$BRANCH"
exec "$ROOT/app/deploy/deploy.sh"
