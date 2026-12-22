"""Telegram Bot API calls. The token is part of the URL: it never reaches a log."""
import requests

API = "https://api.telegram.org/bot{token}/{method}"
TIMEOUT = 10


class TelegramTimeout(Exception):
    """No answer: the message may have been delivered."""


class TelegramError(Exception):
    def __init__(self, message, permanent=False):
        super().__init__(message)
        self.permanent = permanent


def _call(token, method, payload):
    try:
        response = requests.post(API.format(token=token, method=method), json=payload, timeout=TIMEOUT)
    except requests.Timeout:
        raise TelegramTimeout("Telegram did not answer in time") from None
    except requests.RequestException as error:
        # the exception text holds the URL (with the token): keep only its type
        raise TelegramError(f"connection error: {type(error).__name__}") from None
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code == 200 and data.get("ok"):
        return data.get("result") or {}
    description = str(data.get("description") or f"HTTP {response.status_code}")[:200]
    permanent = response.status_code in (400, 401, 403, 404)
    raise TelegramError(description, permanent=permanent)


def send_message(token, chat_id, text):
    result = _call(token, "sendMessage", {"chat_id": chat_id, "text": text, "disable_web_page_preview": True})
    return str(result.get("message_id") or "")


def get_chat(token, chat_id):
    result = _call(token, "getChat", {"chat_id": chat_id})
    return result.get("title") or result.get("username") or result.get("first_name") or str(chat_id)
