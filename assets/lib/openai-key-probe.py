#!/usr/bin/env python3
"""Ask OpenAI for one embedding with each key the agent's memory uses; print «ok» or why not, in plain Ukrainian.

10.12.2026: a student's Novsky Starter install stopped twice on «базові можливості Novsky Starter ще не готові».
memory-index keeps OpenAI's answer to itself (at runtime it falls back to keyword search), so the line Novsky showed
could not tell a wrong key from an empty balance. install-core runs this from the kit only when that foundation check
fails, as the agent user, with the agent's memory-index as its argument: the keys are memory-index's own
(openai_keys(): its consent marker, the connection store over the channel env), read in this process, never printed.
The model and size are memory-index's too, so a key this accepts is a key the memory can use.

Only fixed sentences are printed (a refusal's own text could echo part of a key), redirects are refused so the key
never travels to another address, and the exit status is 0 whenever a line was printed, since install-core runs
under set -euo pipefail.

usage: openai-key-probe.py <path to the agent's memory-index>
"""
from __future__ import annotations

import http.client
import json
import runpy
import sys
import time
import urllib.error
import urllib.request

EMBED_MODEL = "text-embedding-3-small"
EMBED_DIMS = 512
ATTEMPT_SECONDS = 25
BUDGET_SECONDS = 65  # install-core gives the whole probe 75 s


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # the 3xx itself becomes the answer


OPENER = urllib.request.build_opener(NoRedirect)
BILLING = "поповни баланс у platform.openai.com → Settings → Billing"


def reason_for(status: int, error: object) -> str:
    """The sentence for one refusal. OpenAI's codes come first: a type can be the same for different causes."""
    error = error if isinstance(error, dict) else {}
    code, kind = str(error.get("code") or ""), str(error.get("type") or "")
    if code == "credit_balance_exhausted":
        return f"закінчився передплачений баланс OpenAI API (credit_balance_exhausted): {BILLING}"
    if code.endswith(("_spend_limit_exceeded", "_usage_limit_exceeded")):
        return f"досягнуто ліміту витрат OpenAI ({code}): підніми або зніми ліміт у platform.openai.com → Limits"
    if code == "insufficient_quota" or kind == "insufficient_quota":
        return f"на рахунку OpenAI API немає коштів або вичерпано квоту (insufficient_quota): {BILLING}"
    if code == "invalid_api_key":
        return "OpenAI не приймає ключ (invalid_api_key): він неправильний, видалений або відкликаний, потрібен новий ключ"
    if code == "ip_not_authorized":
        return ("OpenAI не пускає запити з адреси цього сервера (ip_not_authorized): "
                "додай її в IP allowlist проєкту або організації OpenAI")
    if code == "unsupported_country_region_territory":
        return ("OpenAI не обслуговує країну, з якої йде запит (unsupported_country_region_territory): "
                "так визначилась адреса сервера або його проксі")
    if code == "model_not_found":
        return (f"ключу недоступна модель {EMBED_MODEL} (model_not_found): "
                "дозволь її в налаштуваннях проєкту OpenAI (Limits)")
    if code in ("rate_limit_exceeded", "slow_down") or kind == "rate_limit_error":
        return "OpenAI тимчасово обмежив частоту запитів (429): повтори за кілька хвилин"
    if 300 <= status < 400:
        return f"api.openai.com відповів переадресацією (HTTP {status}): запит зупинено, щоб ключ не пішов на іншу адресу"
    if status == 401:
        return ("OpenAI не пустив ключ (HTTP 401): перевір, що ключ правильний, належить потрібному проєкту "
                "й організації і має доступ до embeddings")
    if status == 429:
        return f"OpenAI відмовив (HTTP 429): перевір баланс і ліміти витрат; {BILLING}"
    if status in (403, 404):
        return f"OpenAI відмовив (HTTP {status}): перевір доступ проєкту до моделі {EMBED_MODEL}"
    return f"OpenAI відмовив (HTTP {status})"


def probe_reason(key: str, seconds: float = ATTEMPT_SECONDS) -> str | None:
    """None when OpenAI makes a vector with this key; otherwise the sentence for its answer."""
    request = urllib.request.Request(
        "https://api.openai.com/v1/embeddings",
        data=json.dumps({"model": EMBED_MODEL, "dimensions": EMBED_DIMS, "input": ["ping"]}).encode(),
        headers={"authorization": f"Bearer {key}", "content-type": "application/json"},
    )
    try:
        with OPENER.open(request, timeout=seconds) as response:
            body = json.loads(response.read())
        if isinstance(body, dict) and body.get("data"):
            return None
        return reason_for(200, body.get("error") if isinstance(body, dict) else None)
    except urllib.error.HTTPError as refusal:
        try:
            error = json.loads(refusal.read()).get("error")
        except (ValueError, AttributeError, OSError, http.client.HTTPException):
            error = None
        return reason_for(refusal.code, error)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, http.client.HTTPException):
        return "сервер не зміг зʼєднатися з api.openai.com або відповідь обірвалась: перевір мережу сервера або його проксі"


def load_keys(memory_index: str) -> list[str] | None:
    """The keys memory-index itself would use, by its own openai_keys(); None when it cannot be read."""
    try:
        keys = runpy.run_path(memory_index, run_name="openai_key_probe_source")["openai_keys"]()
    except Exception:  # an unreadable or older memory-index: say so, never stop the installer's own message
        return None
    return [key for key in keys if isinstance(key, str) and key.strip()]


def probe_line(keys: list[str] | None) -> str:
    """«ok» when one key makes a vector; otherwise why not, the spare key's answer after the main one's."""
    if keys is None:
        return "не вдалося прочитати ключі памʼяті агента"
    if not keys:
        return "ключа OpenAI для памʼяті немає: його не внесли при встановленні або векторну памʼять вимкнено"
    deadline, reasons = time.monotonic() + BUDGET_SECONDS, []
    for key in keys:
        left = deadline - time.monotonic()
        if left <= 1:
            break
        reason = probe_reason(key, min(ATTEMPT_SECONDS, left))
        if reason is None:
            return "ok"
        reasons.append(reason)
    if not reasons:
        return "сервер не зміг зʼєднатися з api.openai.com: перевір мережу сервера або його проксі"
    return reasons[0] + (f"; запасний ключ: {reasons[1]}" if len(reasons) > 1 and reasons[1] != reasons[0] else "")


if __name__ == "__main__":
    print(probe_line(load_keys(sys.argv[1]) if len(sys.argv) == 2 else None))
