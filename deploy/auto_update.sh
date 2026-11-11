#!/bin/bash
# Render gibi: GitHub'daki main dalı değişince sunucuyu kendiliğinden günceller.
# onenotes-autodeploy.timer her dakika çalıştırır (kullanıcı: enes).
# GitHub'a salt okunur deploy anahtarıyla (~/.ssh/github_onenotes) bağlanır.
set -euo pipefail
REPO=/opt/onenotes/repo.git
GITHUB=git@github.com:Enesaydnn7/OneNotes.git
DEPLOYED=/opt/onenotes/.deployed
export GIT_SSH_COMMAND="ssh -i $HOME/.ssh/github_onenotes -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=15"

remote=$(git --git-dir="$REPO" ls-remote "$GITHUB" refs/heads/main | cut -f1)
[ -n "$remote" ] || { echo "GitHub'a ulaşılamadı."; exit 1; }
current=$(cat "$DEPLOYED" 2>/dev/null || true)
[ "$remote" = "$current" ] && exit 0

echo "Yeni sürüm bulundu: ${current:0:7} -> ${remote:0:7}"
# --force: GitHub'da geçmiş yeniden yazılsa da (squash) sunucu onu izler.
git --git-dir="$REPO" fetch -q --force "$GITHUB" +refs/heads/main:refs/heads/main
exec /opt/onenotes/app/deploy/deploy.sh
