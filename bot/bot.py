"""Private WireDesk Telegram control panel. No third-party Python packages."""

import datetime
import http.client
import json
import logging
import os
import re
import secrets
import subprocess
import time
from pathlib import Path

HELPER = "/opt/wiredesk-agent/agent.py"
ALIASES = Path("/var/lib/wiredesk-bot/names.json")
CONFIG = Path("/etc/wiredesk-bot.json")


def ask(target, data):
    if target == "local":
        cmd = ["/usr/bin/sudo", "-n", HELPER]
    else:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}", target):
            raise ValueError()
        cmd = [
            "/usr/bin/ssh",
            "-T",
            "-oBatchMode=yes",
            "-oStrictHostKeyChecking=yes",
            "-oClearAllForwardings=yes",
            "-oConnectTimeout=6",
            target,
            "sudo",
            "-n",
            HELPER,
        ]
    result = subprocess.run(
        cmd,
        input=json.dumps(data, ensure_ascii=False) + "\n",
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=22,
        check=True,
    )
    return json.loads(result.stdout)


def telegram(token, method, **body):
    con = http.client.HTTPSConnection("api.telegram.org", timeout=40)
    try:
        con.request(
            "POST",
            "/bot" + token + "/" + method,
            json.dumps(body).encode(),
            {"Content-Type": "application/json"},
        )
        res = con.getresponse()
        if res.status != 200:
            raise RuntimeError("Telegram API")
        data = json.loads(res.read(8 << 20))
        if not data["ok"]:
            raise RuntimeError("Telegram API")
        return data["result"]
    finally:
        con.close()


def stamp(value):
    return (
        datetime.datetime.fromtimestamp(value, datetime.timezone.utc).strftime(
            "%d.%m.%Y %H:%M UTC"
        )
        if value
        else "—"
    )


def detail(row):
    lines = [row["name"], "⏸ Приостановлен" if row["paused"] else "Доступ включён"]
    if "expires" in row:
        lines += [
            "До " + stamp(row["expires"]),
            f'Устройства  {row["online"]} / {row["devices"]}',
        ]
        if 0 < row["expires"] < time.time():
            lines[1] = "Срок истёк"
    if "last" in row:
        lines.append("Последнее рукопожатие  " + stamp(row["last"]))
    if "traffic" in row:
        lines.append(f'Трафик  {row["traffic"]/1048576:.1f} МиБ')
    return "\n".join(lines)


class Panel:
    def __init__(self, owner, servers, api, request=ask):
        if type(owner) != int or owner <= 0 or not 1 <= len(servers) <= 30:
            raise ValueError("Check owner and servers")
        self.owner, self.servers, self.api, self.request = owner, servers, api, request
        self.buttons = {}
        self.prompt = None
        self.names = json.loads(ALIASES.read_text()) if ALIASES.exists() else {}

    def send(self, text, buttons=(), prompt=None):
        self.buttons = {}
        self.prompt = None
        keyboard = []
        for title, action in buttons:
            key = secrets.token_urlsafe(16)
            self.buttons[key] = (time.monotonic() + 300, action)
            keyboard.append([{"text": title, "callback_data": key}])
        markup = (
            {"force_reply": True, "selective": True}
            if prompt
            else {"inline_keyboard": keyboard}
        )
        reply = self.api(
            "sendMessage",
            chat_id=self.owner,
            text=text,
            reply_markup=markup,
            protect_content=True,
        )
        if prompt:
            self.prompt = (time.monotonic() + 180, reply["message_id"], prompt)

    def home(self):
        self.send(
            "WireDesk  /  Мои VPS\nВыберите сервер. Команда /start открывает главное меню.",
            [("🖥 " + name, ("server", name)) for name in self.servers],
        )

    def perform(self, action):
        op, *args = action
        if op == "home":
            return self.home()
        name, *values = args
        target = self.servers[name]

        def call(a, **fields):
            return self.request(target, dict(action=a, **fields))

        back = ("‹ К серверу", ("server", name))
        menu = ("Все VPS", ("home",))
        if op == "server":
            info = call("health")
            mode = info["mode"]
            unit = info.get("unit")
            txt = (
                f'{name}  ·  {mode.upper()}\nВ работе  {info["uptime"]//3600} ч\n'
                f'Нагрузка за минуту  {info["load"]}\nПамять  {info["ram"]}%   •   Диск  {info["disk"]}%'
            )
            buttons = [
                ("Профили", ("list", name, mode, 0)),
                ("Обновить", ("server", name)),
            ]
            if unit:
                txt += f'\n{unit}  ·  {info["state"]}'
                buttons.append(
                    (
                        "Перезапустить VPN",
                        (
                            "confirm",
                            name,
                            {"action": "restart", "unit": unit},
                            "Перезапуск "
                            + unit
                            + " прервёт соединения. Возможна потеря доступа к VPS.",
                        ),
                    )
                )
            return self.send(txt, buttons + [menu])
        if op == "confirm":
            payload, description = values
            return self.send(
                name
                + "\n"
                + description
                + "\n\nПодтвердите действие в течение 5 минут.",
                [
                    ("Подтверждаю", ("execute", name, payload)),
                    ("Отмена", ("server", name)),
                ],
            )
        if op == "execute":
            (payload,) = values
            if payload["action"] == "alias":
                names = {**self.names, target + "/" + payload["id"]: payload["label"]}
                tmp = ALIASES.with_suffix(".tmp")
                tmp.write_text(json.dumps(names, ensure_ascii=False))
                tmp.replace(ALIASES)
                self.names = names
                return self.send("Имя устройства сохранено в боте.", [back, menu])
            if self.request(target, payload) is not True:
                raise RuntimeError()
            return self.send(
                name + "\nГотово. Обновите список для проверки.", [back, menu]
            )
        mode, page = values[:2]
        q = mode == "qwdtt"

        def display(row):
            label = self.names.get(target + "/" + row["id"])
            return label + " · " + row["name"] if label and not q else row["name"]

        if op == "list":
            rows = call("list")
            start = page * 7
            buttons = [
                (
                    ("⏸ " if r["paused"] else "• ") + display(r) + " · " + r["id"][:6],
                    ("row", name, mode, page, r["id"]),
                )
                for r in rows[start : start + 7]
            ]
            if page:
                buttons.append(("← Назад", ("list", name, mode, page - 1)))
            if len(rows) > start + 7:
                buttons.append(("Далее →", ("list", name, mode, page + 1)))
            buttons.append(
                (
                    "＋ Подписка" if q else "＋ Устройство",
                    ("input", name, mode, page, ""),
                )
            )
            return self.send(f"{name}  /  Профили · {len(rows)}", buttons + [back])
        uid = values[2]
        if op == "row":
            (row,) = [r for r in call("list") if r["id"] == uid]
            row["name"] = display(row)
            action, title = (
                ("resume", "Возобновить")
                if row["paused"]
                else ("pause", "Приостановить")
            )
            warning = (
                "" if q else "\nИзменится конфигурация VPN. Счётчики пира сбросятся."
            )
            options = [
                (
                    title,
                    (
                        "confirm",
                        name,
                        {"action": action, "id": uid},
                        title
                        + " доступ "
                        + row["name"]
                        + " · "
                        + uid[:6]
                        + "?"
                        + warning,
                    ),
                )
            ]
            if q:
                options.append(("Изменить подписку", ("input", name, mode, page, uid)))
            else:
                options.append(("Имя устройства", ("alias", name, mode, page, uid)))
            return self.send(
                name + "  /  " + uid[:6] + "\n" + detail(row),
                options + [("‹ Профили", ("list", name, mode, page))],
            )
        if op == "alias":
            return self.send(
                "Ответьте новым именем устройства, до 30 символов. Отмена — /start",
                prompt=(name, "alias", uid),
            )
        if op == "input":
            text = (
                (
                    "Ответьте в формате\nНазвание | дней от сегодня | лимит устройств\nПример: Ноутбук | 30 | 2"
                    + ("\n0 дней сохраняет старую дату." if uid else "")
                )
                if q
                else (
                    "Ответьте в формате\nIPv4/32 | публичный ключ устройства\nБерите публичный ключ из WireDesk. "
                    "Никогда не отправляйте приватный ключ, пароль или файл .conf."
                )
            )
            self.send(name + "\n" + text + "\nОтмена — /start", prompt=(name, q, uid))

    def receive(self, prompt, text):
        name, q, uid = prompt
        fields = [x.strip() for x in text.split("|")]
        if q == "alias":
            if not 1 <= len(text) <= 30 or not text.isprintable():
                raise ValueError()
            payload = dict(action="alias", id=uid, label=text)
            desc = "Назвать устройство " + uid[:6] + " «" + text + "»?"
        elif q:
            label, days, devices = fields
            if not (
                1 <= len(label) <= 40
                and 0 <= int(days) <= 365
                and (uid or int(days))
                and 1 <= int(devices) <= 1000
            ):
                raise ValueError()
            payload = dict(
                action="update" if uid else "create",
                name=label,
                days=int(days),
                devices=int(devices),
                id=uid,
            )
            desc = (
                ("Изменить" if uid else "Создать")
                + " подписку «"
                + label
                + "»\nСрок от сегодня, дней: "
                + days
                + "\nУстройств: "
                + devices
            )
        else:
            addr, key = fields
            if not re.fullmatch(
                r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}/32", addr
            ) or not re.fullmatch(r"[A-Za-z0-9+/]{43}=", key):
                raise ValueError()
            payload = dict(action="add", address=addr, public=key)
            desc = (
                "Добавить устройство с адресом "
                + addr
                + " и публичным ключом "
                + key[:7]
                + "…"
                + key[-5:]
                + "?"
            )
        self.perform(("confirm", name, payload, desc))

    def process(self, update):
        cb = update.get("callback_query")
        msg = (cb or {}).get("message") or update.get("message", {})
        chat = msg.get("chat", {})
        sender = (cb or msg).get("from", {})
        if (
            chat.get("type") != "private"
            or chat.get("id") != self.owner
            or sender.get("id") != self.owner
            or sender.get("is_bot")
        ):
            return
        if cb:
            item = self.buttons.pop(cb.get("data"), None)
            self.api("answerCallbackQuery", callback_query_id=cb["id"])
            if not item or item[0] < time.monotonic():
                return self.home()
            self.buttons.clear()
            return self.perform(item[1])
        text = msg.get("text", "").strip()
        if text in ("/start", "/cancel", "/servers", "/help"):
            return self.home()
        if self.prompt:
            expires, mid, prompt = self.prompt
            if (
                expires > time.monotonic()
                and msg.get("reply_to_message", {}).get("message_id") == mid
            ):
                self.prompt = None
                return self.receive(prompt, text)
        self.home()


def main():
    conf = json.loads(CONFIG.read_text())
    token = Path("/etc/wiredesk-bot.token").read_text().strip()
    if not re.fullmatch(r"[0-9]+:[a-zA-Z0-9_-]{25,}", token):
        raise SystemExit("Check bot token file")

    def api(method, **kw):
        return telegram(token, method, **kw)

    bot = Panel(conf["owner"], conf["servers"], api)
    offset = 0
    while True:
        try:
            updates = api(
                "getUpdates",
                offset=offset,
                timeout=25,
                allowed_updates=["message", "callback_query"],
            )
            for update in updates:
                offset = update["update_id"] + 1
                try:
                    bot.process(update)
                except Exception:
                    logging.warning("Request failed, update %d", offset - 1)
                    bot.send(
                        "Не удалось подтвердить результат. Проверьте формат, состояние VPS и список профилей перед повтором.",
                        [("Меню", ("home",))],
                    )
        except Exception:
            logging.warning(
                "Telegram unavailable. Check connectivity, token and polling conflicts."
            )
            time.sleep(8)


if __name__ == "__main__":
    main()
