#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
if [[ $EUID != 0 ]]; then echo "Запустите через sudo bash install.sh"; exit 1; fi
for tool in python3 sudo visudo systemctl timeout; do command -v "$tool" >/dev/null || { echo "Не установлен $tool"; exit 1; }; done
role=${1:-both}
[[ $role == both || $role == agent || $role == panel ]] || exit 1
if ! id wiredeskbot >/dev/null 2>&1; then
  useradd --system --user-group --create-home --home-dir /var/lib/wiredeskbot --shell /bin/sh wiredeskbot
fi
if [[ $role != panel ]]; then
  if [[ ! -e /etc/wiredesk-agent.json ]]; then
    read -rp 'Тип сервера (wg, awg или qwdtt): ' mode
    case "$mode" in
      wg|awg)
        read -rp 'Имя интерфейса (например wg0): ' iface
        [[ $iface =~ ^[a-zA-Z0-9][a-zA-Z0-9_-]{0,14}$ ]] || exit 1
        printf '{"mode":"%s","interface":"%s"}\n' "$mode" "$iface" >/etc/wiredesk-agent.json ;;
      qwdtt) echo '{"mode":"qwdtt","port":56002}' >/etc/wiredesk-agent.json ;;
      *) exit 1 ;;
    esac
  fi
  install -d -o root -g root -m 755 /opt/wiredesk-agent
  install -o root -g root -m 755 agent.py /opt/wiredesk-agent/
  src=register.py
  [[ -f $src ]] || src=../register.py
  install -o root -g root -m 644 "$src" /opt/wiredesk-agent/register.py
  tmp=$(mktemp)
  trap 'rm -f "$tmp"' EXIT
  echo 'wiredeskbot ALL=(root) NOPASSWD: /opt/wiredesk-agent/agent.py ""' >"$tmp"
  visudo -cf "$tmp"
  install -o root -g root -m 440 "$tmp" /etc/sudoers.d/wiredesk-bot
  echo '{"action":"health"}' | sudo -u wiredeskbot sudo -n /opt/wiredesk-agent/agent.py
fi
[[ $role == agent ]] && exit 0
install -d -o root -g root -m 755 /opt/wiredesk-bot
install -o root -g root -m 644 bot.py /opt/wiredesk-bot/
if [[ ! -f /etc/wiredesk-bot.json ]]; then
  read -rp 'Ваш числовой Telegram ID: ' owner
  [[ $owner =~ ^[1-9][0-9]{0,15}$ ]] || exit 1
  target=local
  if [[ $role == panel ]]; then
    read -rp 'SSH-алиас первого VPS: ' target
    [[ $target =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}$ ]] || exit 1
  fi
  printf '{"owner":%s,"servers":{"VPS":"%s"}}\n' "$owner" "$target" >/etc/wiredesk-bot.json
fi
if [[ ! -s /etc/wiredesk-bot.token ]]; then
  read -rsp 'Токен нового бота от @BotFather (ввод скрыт): ' token
  echo
  [[ $token =~ ^[0-9]+:[a-zA-Z0-9_-]{25,}$ ]] || { echo 'Проверьте токен'; exit 1; }
  printf '%s\n' "$token" >/etc/wiredesk-bot.token
  unset token
fi
chown root:wiredeskbot /etc/wiredesk-bot.{json,token}
chmod 640 /etc/wiredesk-bot.{json,token}
install -o root -g root -m 644 wiredesk-bot.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable wiredesk-bot
systemctl restart wiredesk-bot
echo 'Откройте личный чат бота и отправьте /start. Для диагностики: journalctl -u wiredesk-bot -n 20'
