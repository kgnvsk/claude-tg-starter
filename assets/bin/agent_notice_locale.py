#!/usr/bin/env python3
"""Opt-in Russian, Polish or English for kit-owned notices; existing agents keep Ukrainian copy.

Only OWNER_NOTICE_LOCALE in the agent's live profile selects these notices.
VAULT_LOCALE configures the web vault and must not change Telegram copy.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import stat


RUSSIAN_NOTICES = {
    "backup.ok": "✅ Приватная резервная копия обновлена и проверена.",
    "backup.scheduled": "✅ Приватная резервная копия обновлена по расписанию.",
    "backup.connected": "✅ Приватный репозиторий GitHub подключён, первая копия проверена.",
    "backup.configured": "✅ Резервное копирование в приватный репозиторий настроено и проверено.",
    "backup.history-unsafe": "Копирование остановлено: в истории Git есть секреты. Автоматически переписывать историю не буду.",
    "backup.history-unverifiable": "Копирование остановлено: не удалось проверить всю историю Git.",
    "backup.error": "Резервное копирование не выполнено.",
    "reminder.memory_backup": (
        "Привет! Хочешь, чтобы у тебя была ещё одна копия моей памяти? Я могу каждый день сохранять её в твоём приватном хранилище на GitHub.\n\n"
        "GitHub похож на Google Диск для разработчиков. Если с сервером что-то случится, из копии можно будет восстановить мои знания, правила и настройки.\n\n"
        "Напиши «Настроить резервную копию». Я помогу создать аккаунт, если его ещё нет, и всё настрою.\n\n"
        "Больше не напоминать? Напиши «не напоминай о настройке»."
    ),
    "queue.restarted": (
        "Процесс агента перезапущен после подтверждённого лимита Claude. "
        "Сохранённый запрос ждёт продолжения с прежним контекстом."
    ),
    "queue.overloaded": "⚠️ Anthropic сейчас перегружен. Запрос сохранён; продолжу его после восстановления доступа.",
    "queue.owner_overloaded": (
        "⚠️ Один из разрешённых чатов не получил ответ: Anthropic перегружен. "
        "Запрос сохранён для продолжения после восстановления доступа."
    ),
    "queue.owner_limit": (
        "⏳ Один из разрешённых чатов не получил ответ из-за лимита Claude. "
        "Запрос сохранён для продолжения после сброса лимита."
    ),
    "queue.background_paused": (
        "⏳ Лимит Claude приостановил задачу. Запрос и контекст сохранены; "
        "продолжу после восстановления доступа."
    ),
    "queue.hung_stopped": (
        "⚠️ Работа над этим запросом зависала трижды, поэтому я её остановил, чтобы не задерживать другие сообщения. "
        "Отправь его снова, если он ещё нужен."
    ),
    "queue.silent_worker": (
        "Фоновая задача запроса {requests} не отвечает: нет ни результата, ни обновлений. "
        "Она больше не задерживает другие сообщения. Если она зависла, пришли /unstick, и запрос выполнится заново."
    ),
    "queue.silent_unconfirmed": (
        "Не знаю, дошло ли сообщение о фоновой задаче запроса {requests}: "
        "процесс прервался или Telegram не подтвердил отправку. Она больше не задерживает другие сообщения."
    ),
    "queue.unread_end": (
        "Служебное уведомление о фоновой задаче запроса {requests} не распознано "
        "(возможно, обновился Claude CLI). Ответ агента на этот запрос больше не ждёт задачу."
    ),
    "queue.unread_timeout": (
        "Служебное уведомление о фоновой задаче запроса {requests} не распознано. "
        "Ожидание этой задачи снято по установленному таймауту."
    ),
    "queue.accepted": "Принял, отвечу чуть позже",
    "queue.edit_resend": "Вижу правку. Пришли её новым сообщением — тогда я её учту.",
    "join.request": "Заявка на вступление в группу",
    "queue.login_refused": (
        "⚠️ Claude не принимает мой вход, поэтому запросы сейчас не выполняются. Все они сохранены: "
        "как только вход восстановится, выполню их по очереди — отправлять повторно не нужно. "
        "Ссылка для входа — командой /relogin."
    ),
    "queue.account_unavailable": (
        "⚠️ Агент временно недоступен из-за состояния аккаунта Claude. Требуется действие владельца."
    ),
    "queue.subscription_expired": (
        "⚠️ Claude сообщил, что подписка закончилась. Открой Claude → Settings → Billing и проверь продление. "
        "После продления напиши /relogin, если нужно войти заново. Повторять это сообщение автоматически не буду."
    ),
    "queue.subscription_required": (
        "⚠️ Claude сообщил, что активной подписки нет. Проверь план в Claude → Settings → Billing. "
        "После подключения напиши /relogin, если нужно войти заново. Повторять это сообщение автоматически не буду."
    ),
    "queue.billing": (
        "⚠️ Claude сообщил о проблеме с оплатой или недостаточном балансе. "
        "Проверь оплату в аккаунте Claude или Anthropic Console, который использует агент. "
        "Повторять это сообщение автоматически не буду."
    ),
    # The reminder worker fills the {placeholders} after choosing the language.
    "schedule.interrupted": (
        "⚠️ Автоматическая задача «{task}» прервалась, не завершившись (запуск {time}). "
        "Автоматически не перезапускаю, чтобы не повторить её действия; проверь, что успело прийти."
    ),
    "schedule.interrupted_retry": (
        "⚠️ Автоматическая задача «{task}» прервалась, не завершившись (запуск {time}). "
        "Она только собирает и отправляет данные, поэтому запускаю её ещё раз."
    ),
    "schedule.late": "Напоминание опоздало — вот оно:",
    "schedule.late_limit": "Запуск в {time} ждал, пока сбросится лимит Claude, — вот результат:",
    "schedule.lock_broken": (
        "⚠️ Планировщик задач стоял с {time}: его замок держал процесс от прерванного запуска. "
        "Замок заменён, ничего не останавливая; задачи снова выполняются."
    ),
    "schedule.refused": (
        "⚠️ Не удалось доставить результат задачи «{task}»{where}: Telegram его отклонил. "
        "Автоматически не повторяю; проверь чат и задачу."
    ),
    "schedule.unconfirmed": (
        "⚠️ Не удалось подтвердить доставку результата задачи «{task}»{where}. "
        "Он мог прийти, поэтому автоматически не повторяю, чтобы не создать дубль."
    ),
    "schedule.chat": " в чат {chat}",
    "schedule.digest": "📋 Автоматические задачи за сутки — что не сработало:",
    "schedule.digest_failed": "• «{task}» — не выполнено {count} раз; последняя причина: {reason}",
    "schedule.digest_unheard": " (без отдельного уведомления: {unheard})",
    "schedule.digest_missed": "• «{task}» — должна была запуститься {time}, но не запустилась",
    "schedule.digest_error": "ошибка выполнения",
    "schedule.digest_refused": "Telegram отклонил результат",
    "schedule.digest_uncertain": "запуск прервался или доставка не подтверждена",
    "reminder.undelivered": "⚠️ Не удалось доставить напоминание «{name}». Telegram отклонил: {reason}",
    "secretary.channel_down": "⚠️ Секретарь в {channel} сейчас не слушает: {problem}",
    "secretary.forward": "📩 {channel} · {name}: «{text}»\nОтвет не подготовлен.",
    "secretary.forward_limit": "📩 {channel} · {name}: «{text}»\nОтвет не подготовлен: исчерпан лимит Claude.",
    "secretary.forward_login": "📩 {channel} · {name}: «{text}»\nОтвет не подготовлен: Claude не принимает вход.",
    "secretary.escalate": "📩 {channel} · {name}: «{text}»\nНужен ты: {reason}",
    "secretary.escalate_note": "Нужен ты: {reason}",
    "secretary.proposal": (
        "📩 {channel} · {name}: «{text}»\n\nПредлагаю ответить:\n«{draft}»{note}\n\n"
        "Отправить? Скажи «да» или напиши свой вариант. [{id}]"
    ),
    "secretary.cap": (
        "⚠️ {channel} · {name}: слишком много сообщений за час — дальше отвечай сам или дождись, "
        "пока лимит освободится.\nПоследнее: «{text}»"
    ),
    "secretary.send_failed": "⚠️ {channel} · {name}: ответ не ушёл ({error}).\nСообщение: «{text}»",
    "secretary.new_lead": "🆕 {channel} · {name}: «{text}»\nОтвечаю сам: «{reply}»",
}


# Polish and English (03.10.2026, the owner: one agent speaks Polish, and every kit-owned notice with it).
# The same keys as RUSSIAN_NOTICES, the same {placeholders}; a missing key falls back to Ukrainian.
POLISH_NOTICES = {
    "backup.ok": "✅ Prywatna kopia zapasowa zaktualizowana i sprawdzona.",
    "backup.scheduled": "✅ Prywatna kopia zapasowa zaktualizowana zgodnie z harmonogramem.",
    "backup.connected": "✅ Prywatne repozytorium GitHub podłączone, pierwsza kopia sprawdzona.",
    "backup.configured": "✅ Kopia zapasowa do prywatnego repozytorium skonfigurowana i sprawdzona.",
    "backup.history-unsafe": "Kopiowanie zatrzymane: w historii Git są sekrety. Nie będę automatycznie przepisywać historii.",
    "backup.history-unverifiable": "Kopiowanie zatrzymane: nie udało się sprawdzić całej historii Git.",
    "backup.error": "Kopia zapasowa nie została wykonana.",
    "reminder.memory_backup": (
        "Cześć! Czy chcesz mieć dodatkową kopię mojej pamięci? Mogę ją codziennie zapisywać w prywatnym folderze na Twoim koncie GitHub.\n\n"
        "GitHub działa trochę jak Dysk Google dla programistów. Gdyby serwer uległ awarii, z kopii będzie można odzyskać moją wiedzę, zasady i ustawienia.\n\n"
        "Napisz „Skonfiguruj kopię zapasową”. Jeśli nie masz jeszcze konta, pomogę Ci je założyć i wszystko skonfiguruję.\n\n"
        "Nie chcesz więcej przypomnień? Napisz „nie przypominaj o konfiguracji”."
    ),
    "queue.restarted": (
        "Proces agenta został uruchomiony ponownie po potwierdzonym limicie Claude. "
        "Zapisane zapytanie czeka na kontynuację z dotychczasowym kontekstem."
    ),
    "queue.overloaded": "⚠️ Anthropic jest teraz przeciążony. Zapytanie zapisane; wrócę do niego, gdy dostęp wróci.",
    "queue.owner_overloaded": (
        "⚠️ Jeden z dozwolonych czatów nie dostał odpowiedzi: Anthropic jest przeciążony. "
        "Zapytanie zapisane do kontynuacji po przywróceniu dostępu."
    ),
    "queue.owner_limit": (
        "⏳ Jeden z dozwolonych czatów nie dostał odpowiedzi z powodu limitu Claude. "
        "Zapytanie zapisane do kontynuacji po zresetowaniu limitu."
    ),
    "queue.background_paused": (
        "⏳ Limit Claude wstrzymał zadanie. Zapytanie i kontekst zapisane; "
        "będę kontynuować po przywróceniu dostępu."
    ),
    "queue.hung_stopped": (
        "⚠️ Praca nad tym zapytaniem zawiesiła się trzy razy, więc ją zatrzymałem, żeby nie blokować innych wiadomości. "
        "Wyślij je ponownie, jeśli nadal jest potrzebne."
    ),
    "queue.silent_worker": (
        "Zadanie w tle dla zapytania {requests} nie odpowiada: brak wyniku i aktualizacji. "
        "Nie blokuje już innych wiadomości. Jeśli się zawiesiło, wyślij /unstick, a zapytanie wykona się od nowa."
    ),
    "queue.silent_unconfirmed": (
        "Nie wiem, czy wiadomość o zadaniu w tle dla zapytania {requests} dotarła: "
        "proces został przerwany albo Telegram nie potwierdził wysłania. Nie blokuje już innych wiadomości."
    ),
    "queue.unread_end": (
        "Nie rozpoznano powiadomienia systemowego o zadaniu w tle dla zapytania {requests} "
        "(możliwe, że zaktualizował się Claude CLI). Odpowiedź agenta na to zapytanie nie czeka już na to zadanie."
    ),
    "queue.unread_timeout": (
        "Nie rozpoznano powiadomienia systemowego o zadaniu w tle dla zapytania {requests}. "
        "Oczekiwanie na to zadanie zakończono po ustalonym czasie."
    ),
    "queue.accepted": "Przyjąłem, odpowiem trochę później",
    "queue.edit_resend": "Widzę poprawkę. Wyślij ją w nowej wiadomości — wtedy ją uwzględnię.",
    "join.request": "Prośba o dołączenie do grupy",
    "queue.login_refused": (
        "⚠️ Claude nie przyjmuje mojego logowania, więc zapytania nie są teraz wykonywane. Wszystkie są zapisane: "
        "gdy logowanie wróci, wykonam je po kolei — nie trzeba wysyłać ponownie. "
        "Link do logowania — komendą /relogin."
    ),
    "queue.account_unavailable": (
        "⚠️ Agent jest tymczasowo niedostępny z powodu stanu konta Claude. Potrzebne działanie właściciela."
    ),
    "queue.subscription_expired": (
        "⚠️ Claude poinformował, że subskrypcja wygasła. Otwórz Claude → Settings → Billing i sprawdź przedłużenie. "
        "Po przedłużeniu napisz /relogin, jeśli trzeba zalogować się ponownie. Nie będę automatycznie powtarzać tej wiadomości."
    ),
    "queue.subscription_required": (
        "⚠️ Claude poinformował, że nie ma aktywnej subskrypcji. Sprawdź plan w Claude → Settings → Billing. "
        "Po podłączeniu napisz /relogin, jeśli trzeba zalogować się ponownie. Nie będę automatycznie powtarzać tej wiadomości."
    ),
    "queue.billing": (
        "⚠️ Claude zgłosił problem z płatnością lub niewystarczające saldo. "
        "Sprawdź płatność w koncie Claude lub Anthropic Console, którego używa agent. "
        "Nie będę automatycznie powtarzać tej wiadomości."
    ),
    "schedule.interrupted": (
        "⚠️ Automatyczne zadanie «{task}» przerwało się przed zakończeniem (uruchomienie {time}). "
        "Nie uruchamiam go ponownie automatycznie, żeby nie powtórzyć jego działań; sprawdź, co zdążyło dotrzeć."
    ),
    "schedule.interrupted_retry": (
        "⚠️ Automatyczne zadanie «{task}» przerwało się przed zakończeniem (uruchomienie {time}). "
        "Ono tylko zbiera i wysyła dane, więc uruchamiam je jeszcze raz."
    ),
    "schedule.late": "Przypomnienie się spóźniło — oto ono:",
    "schedule.late_limit": "Uruchomienie o {time} czekało na reset limitu Claude — oto wynik:",
    "schedule.lock_broken": (
        "⚠️ Harmonogram zadań stał od {time}: jego blokadę trzymał proces z przerwanego uruchomienia. "
        "Blokadę wymieniono bez zatrzymywania czegokolwiek; zadania znowu się wykonują."
    ),
    "schedule.refused": (
        "⚠️ Nie udało się dostarczyć wyniku zadania «{task}»{where}: Telegram go odrzucił. "
        "Nie ponawiam automatycznie; sprawdź czat i zadanie."
    ),
    "schedule.unconfirmed": (
        "⚠️ Nie udało się potwierdzić dostarczenia wyniku zadania «{task}»{where}. "
        "Mógł dotrzeć, więc nie ponawiam automatycznie, żeby nie utworzyć duplikatu."
    ),
    "schedule.chat": " do czatu {chat}",
    "schedule.digest": "📋 Zadania automatyczne z ostatniej doby — co nie zadziałało:",
    "schedule.digest_failed": "• «{task}» — nie wykonano {count} razy; ostatnia przyczyna: {reason}",
    "schedule.digest_unheard": " (bez osobnego powiadomienia: {unheard})",
    "schedule.digest_missed": "• «{task}» — miało się uruchomić {time}, ale się nie uruchomiło",
    "schedule.digest_error": "błąd wykonania",
    "schedule.digest_refused": "Telegram odrzucił wynik",
    "schedule.digest_uncertain": "uruchomienie się przerwało albo dostarczenie nie zostało potwierdzone",
    "reminder.undelivered": "⚠️ Nie udało się dostarczyć przypomnienia «{name}». Telegram odrzucił: {reason}",
    "secretary.channel_down": "⚠️ Sekretarz w {channel} teraz nie słucha: {problem}",
    "secretary.forward": "📩 {channel} · {name}: «{text}»\nOdpowiedź nie została przygotowana.",
    "secretary.forward_limit": "📩 {channel} · {name}: «{text}»\nOdpowiedź nie została przygotowana: wyczerpany limit Claude.",
    "secretary.forward_login": "📩 {channel} · {name}: «{text}»\nOdpowiedź nie została przygotowana: Claude nie przyjmuje logowania.",
    "secretary.escalate": "📩 {channel} · {name}: «{text}»\nPotrzebuję ciebie: {reason}",
    "secretary.escalate_note": "Potrzebuję ciebie: {reason}",
    "secretary.proposal": (
        "📩 {channel} · {name}: «{text}»\n\nProponuję odpowiedzieć:\n«{draft}»{note}\n\n"
        "Wysłać? Powiedz «tak» albo napisz swoją wersję. [{id}]"
    ),
    "secretary.cap": (
        "⚠️ {channel} · {name}: za dużo wiadomości w ciągu godziny — dalej odpowiadaj sam albo poczekaj, "
        "aż limit się zwolni.\nOstatnia: «{text}»"
    ),
    "secretary.send_failed": "⚠️ {channel} · {name}: odpowiedź nie została wysłana ({error}).\nWiadomość: «{text}»",
    "secretary.new_lead": "🆕 {channel} · {name}: «{text}»\nOdpowiadam sam: «{reply}»",
}

ENGLISH_NOTICES = {
    "backup.ok": "✅ Private backup updated and verified.",
    "backup.scheduled": "✅ Private backup updated on schedule.",
    "backup.connected": "✅ Private GitHub repository connected, first backup verified.",
    "backup.configured": "✅ Backup to a private repository set up and verified.",
    "backup.history-unsafe": "Backup stopped: the Git history contains secrets. I will not rewrite the history automatically.",
    "backup.history-unverifiable": "Backup stopped: the whole Git history could not be checked.",
    "backup.error": "Backup failed.",
    "reminder.memory_backup": (
        "Hi! Would you like an extra copy of my memory? I can save one every day in a private space in your GitHub account.\n\n"
        "GitHub is a bit like Google Drive for developers. If something happens to the server, you can restore my knowledge, rules and settings from the backup.\n\n"
        "Send me “Set up backup”. I’ll help you create an account if you need one and set everything up.\n\n"
        "Want to stop these reminders? Say “don't remind me about the setup”."
    ),
    "queue.restarted": (
        "The agent process was restarted after a confirmed Claude limit. "
        "The saved request is waiting to continue with its context."
    ),
    "queue.overloaded": "⚠️ Anthropic is overloaded right now. The request is saved; I will continue it once access is back.",
    "queue.owner_overloaded": (
        "⚠️ One of the allowed chats got no answer: Anthropic is overloaded. "
        "The request is saved to continue once access is back."
    ),
    "queue.owner_limit": (
        "⏳ One of the allowed chats got no answer because of the Claude limit. "
        "The request is saved to continue after the limit resets."
    ),
    "queue.background_paused": (
        "⏳ The Claude limit paused a task. The request and its context are saved; "
        "I will continue once access is back."
    ),
    "queue.hung_stopped": (
        "⚠️ Work on this request hung three times, so I stopped it to keep other messages moving. "
        "Send it again if you still need it."
    ),
    "queue.silent_worker": (
        "The background task of request {requests} is not responding: no result and no updates. "
        "It no longer holds up other messages. If it is stuck, send /unstick and the request will run again."
    ),
    "queue.silent_unconfirmed": (
        "I don't know whether the message about the background task of request {requests} arrived: "
        "the process was interrupted or Telegram did not confirm the send. It no longer holds up other messages."
    ),
    "queue.unread_end": (
        "A system notice about the background task of request {requests} was not recognised "
        "(Claude CLI may have been updated). The agent's answer to this request no longer waits for the task."
    ),
    "queue.unread_timeout": (
        "A system notice about the background task of request {requests} was not recognised. "
        "Waiting for the task ended after the set timeout."
    ),
    "queue.accepted": "Got it, I'll reply a bit later",
    "queue.edit_resend": "I see the edit. Send it as a new message and I'll take it into account.",
    "join.request": "Request to join the group",
    "queue.login_refused": (
        "⚠️ Claude does not accept my login, so requests are not running right now. All of them are saved: "
        "once the login is back I will run them in order — no need to resend. "
        "For a login link, send /relogin."
    ),
    "queue.account_unavailable": (
        "⚠️ The agent is temporarily unavailable because of the Claude account's state. The owner needs to act."
    ),
    "queue.subscription_expired": (
        "⚠️ Claude reported that the subscription has ended. Open Claude → Settings → Billing and check the renewal. "
        "After renewing, write /relogin if you need to sign in again. I will not repeat this message automatically."
    ),
    "queue.subscription_required": (
        "⚠️ Claude reported that there is no active subscription. Check the plan in Claude → Settings → Billing. "
        "After connecting one, write /relogin if you need to sign in again. I will not repeat this message automatically."
    ),
    "queue.billing": (
        "⚠️ Claude reported a payment problem or insufficient balance. "
        "Check the payment in the Claude account or Anthropic Console the agent uses. "
        "I will not repeat this message automatically."
    ),
    "schedule.interrupted": (
        "⚠️ The automatic task «{task}» was interrupted before it finished (run {time}). "
        "I am not restarting it automatically so as not to repeat its actions; check what arrived."
    ),
    "schedule.interrupted_retry": (
        "⚠️ The automatic task «{task}» was interrupted before it finished (run {time}). "
        "It only collects and sends data, so I am running it again."
    ),
    "schedule.late": "The reminder is late — here it is:",
    "schedule.late_limit": "The run due at {time} waited for the Claude limit to reset — here is the result:",
    "schedule.lock_broken": (
        "⚠️ The task scheduler had been stuck since {time}: its lock was held by a process from an interrupted run. "
        "The lock was replaced without stopping anything; tasks are running again."
    ),
    "schedule.refused": (
        "⚠️ Could not deliver the result of task «{task}»{where}: Telegram rejected it. "
        "I am not retrying automatically; check the chat and the task."
    ),
    "schedule.unconfirmed": (
        "⚠️ Could not confirm delivery of the result of task «{task}»{where}. "
        "It may have arrived, so I am not retrying automatically to avoid a duplicate."
    ),
    "schedule.chat": " to chat {chat}",
    "schedule.digest": "📋 Scheduled tasks over the past day — what did not work:",
    "schedule.digest_failed": "• «{task}» — failed {count} times; last reason: {reason}",
    "schedule.digest_unheard": " (without a separate notice: {unheard})",
    "schedule.digest_missed": "• «{task}» — was due {time} but did not start",
    "schedule.digest_error": "run error",
    "schedule.digest_refused": "Telegram refused the result",
    "schedule.digest_uncertain": "the run broke off or the delivery was not confirmed",
    "reminder.undelivered": "⚠️ Could not deliver the reminder «{name}». Telegram rejected it: {reason}",
    "secretary.channel_down": "⚠️ The secretary in {channel} is not listening right now: {problem}",
    "secretary.forward": "📩 {channel} · {name}: «{text}»\nNo reply prepared.",
    "secretary.forward_limit": "📩 {channel} · {name}: «{text}»\nNo reply prepared: the Claude limit is used up.",
    "secretary.forward_login": "📩 {channel} · {name}: «{text}»\nNo reply prepared: Claude does not accept the login.",
    "secretary.escalate": "📩 {channel} · {name}: «{text}»\nI need you: {reason}",
    "secretary.escalate_note": "I need you: {reason}",
    "secretary.proposal": (
        "📩 {channel} · {name}: «{text}»\n\nI suggest replying:\n«{draft}»{note}\n\n"
        "Send it? Say «yes» or write your own version. [{id}]"
    ),
    "secretary.cap": (
        "⚠️ {channel} · {name}: too many messages within an hour — reply yourself from here or wait "
        "until the limit frees up.\nLast one: «{text}»"
    ),
    "secretary.send_failed": "⚠️ {channel} · {name}: the reply was not sent ({error}).\nMessage: «{text}»",
    "secretary.new_lead": "🆕 {channel} · {name}: «{text}»\nReplying myself: «{reply}»",
}
# The login rescue (claude-auth-rescue) speaks through the same catalog.
RUSSIAN_NOTICES.update({
    'auth.link': "🔐 Привет! Чтобы мы могли продолжить работу, войди в Claude по этой ссылке.\n\n{url}\n\nСкопируй код со страницы и пришли его сюда одним сообщением без других слов. Подожду 10 минут. Если нужно больше времени, нажми /relogin, и я пришлю новую ссылку.",
    'auth.switch_link': '🔐 Переключаю аккаунт Claude по твоей команде. Текущий вход{current} работает, пока не завершишь новый:\n1) Открой ссылку ниже и войди в НУЖНЫЙ аккаунт Claude.\n2) Скопируй код со страницы.\n3) Пришли мне сюда код ОДНИМ сообщением (только код, без слов).\n\n{url}\n\n⏳ Жду код 10 минут. Передумал — ничего не присылай, всё останется как есть. Новая ссылка — командой /relogin.',
    'auth.hidden': 'скрыто',
    'auth.new_login': 'новый вход',
    'auth.previous_login': 'прежнем входе',
    'auth.settings': 'настройках',
    'auth.queued': 'Службу перезапустил, сохранённые запросы остаются в очереди.',
    'auth.zombie_warn': '\n⚠️ В {where} остался {zombies} — старый токен перекрывает новую авторизацию (бот получит 401). Удали эту строку и перезапусти меня.',
    'auth.restored': '✅ Вход в Claude восстановлен. ',
    'auth.switched': '✅ Аккаунт Claude изменён: теперь {who}. ',
    'auth.same_account': '✅ Вход выполнен, но это тот же аккаунт Claude ({who}): если его лимит исчерпан, ответы пойдут после сброса. ',
    'auth.unverified': '✅ Вход в Claude выполнен, но не удалось проверить, какой это аккаунт, поэтому пауза из-за лимита, если она была, остаётся до сброса. ',
    'auth.switched_elsewhere': '✅ Аккаунт Claude уже изменён другим способом: теперь {who}. ',
    'auth.restored_elsewhere': '✅ Вход в Claude уже восстановлен другим способом. ',
    'auth.queue_unchecked': '⚠️ Вход восстановлен, но очередь ещё требует проверки. Запросы сохранены.',
    'auth.transport_failed': '⚠️ Авторизация Claude восстановлена, но Telegram-канал не запустился после двух безопасных перезапусков. Восстановление не отмечено завершённым — нужна проверка канала.',
    'auth.code_rejected': '❌ Код не подошёл (или прислан с лишним текстом). Напиши /relogin — пришлю новую ссылку, попробуем ещё раз.',
    'auth.code_rejected_switch': '❌ Код не подошёл (или прислан с лишним текстом). Остаюсь на {who}. Напиши /relogin — пришлю новую ссылку, попробуем ещё раз.',
    'auth.renew_link': "🔐 Чтобы продолжить работу, войди в тот же аккаунт Claude{current}. Другой выбирай, только если хочешь сменить аккаунт.\n\n{url}\n\nСкопируй код со страницы и пришли его сюда одним сообщением без других слов. Подожду 10 минут. Если нужно больше времени, нажми /relogin, и я пришлю новую ссылку.",
    'auth.renewed': "✅ Вход в Claude обновлён. ",
})
POLISH_NOTICES.update({
    'auth.link': "🔐 Cześć! Zaloguj się ponownie do Claude, korzystając z tego linku. Wtedy możemy wrócić do pracy.\n\n{url}\n\nSkopiuj kod ze strony i wyślij mi sam kod w jednej wiadomości. Poczekam 10 minut. Jeśli potrzebujesz więcej czasu, kliknij /relogin, a wyślę Ci nowy link.",
    'auth.switch_link': '🔐 Przełączam konto Claude na twoje polecenie. Obecne logowanie{current} działa, dopóki nie dokończysz nowego:\n1) Otwórz link poniżej i zaloguj się do WŁAŚCIWEGO konta Claude.\n2) Skopiuj kod ze strony.\n3) Wyślij mi tutaj kod JEDNĄ wiadomością (tylko kod, bez słów).\n\n{url}\n\n⏳ Czekam na kod 10 minut. Zmieniłeś zdanie — nic nie wysyłaj, wszystko zostanie bez zmian. Nowy link — komendą /relogin.',
    'auth.hidden': 'ukryte',
    'auth.new_login': 'nowe logowanie',
    'auth.previous_login': 'poprzednim logowaniu',
    'auth.settings': 'ustawieniach',
    'auth.queued': 'Usługa uruchomiona ponownie, zapisane zapytania zostają w kolejce.',
    'auth.zombie_warn': '\n⚠️ W {where} został {zombies} — stary token przesłania nowe logowanie (bot dostanie 401). Usuń tę linię i uruchom mnie ponownie.',
    'auth.restored': '✅ Logowanie do Claude przywrócone. ',
    'auth.switched': '✅ Konto Claude zmienione: teraz {who}. ',
    'auth.same_account': '✅ Zalogowano, ale to to samo konto Claude ({who}): jeśli jego limit jest wyczerpany, odpowiedzi pójdą po resecie. ',
    'auth.unverified': '✅ Zalogowano do Claude, ale nie udało się sprawdzić, które to konto, więc pauza z powodu limitu, jeśli była, trwa do resetu. ',
    'auth.switched_elsewhere': '✅ Konto Claude zostało już zmienione w inny sposób: teraz {who}. ',
    'auth.restored_elsewhere': '✅ Logowanie do Claude zostało już przywrócone w inny sposób. ',
    'auth.queue_unchecked': '⚠️ Logowanie przywrócone, ale kolejka wymaga jeszcze sprawdzenia. Zapytania zapisane.',
    'auth.transport_failed': '⚠️ Logowanie do Claude przywrócone, ale kanał Telegram nie uruchomił się po dwóch bezpiecznych restartach. Przywrócenia nie oznaczono jako zakończonego — trzeba sprawdzić kanał.',
    'auth.code_rejected': '❌ Kod nie pasuje (albo wysłano go z dodatkowym tekstem). Napisz /relogin — wyślę nowy link, spróbujemy jeszcze raz.',
    'auth.code_rejected_switch': '❌ Kod nie pasuje (albo wysłano go z dodatkowym tekstem). Zostaję przy {who}. Napisz /relogin — wyślę nowy link, spróbujemy jeszcze raz.',
    'auth.renew_link': "🔐 Zaloguj się na to samo konto Claude{current}. Wybierz inne konto tylko wtedy, gdy chcesz je zmienić.\n\n{url}\n\nSkopiuj kod ze strony i wyślij mi sam kod w jednej wiadomości. Poczekam 10 minut. Jeśli potrzebujesz więcej czasu, kliknij /relogin, a wyślę Ci nowy link.",
    'auth.renewed': "✅ Logowanie do Claude odnowione. ",
})
ENGLISH_NOTICES.update({
    'auth.link': "🔐 Hi! Sign in to Claude again using this link so we can get back to work.\n\n{url}\n\nCopy the code from the page and send just the code here in one message. I’ll wait 10 minutes. If you need longer, tap /relogin and I’ll send a new link.",
    'auth.switch_link': "🔐 Switching the Claude account at your command. The current login{current} keeps working until you finish the new one:\n1) Open the link below and sign in to the RIGHT Claude account.\n2) Copy the code from the page.\n3) Send me the code here in ONE message (just the code, no words).\n\n{url}\n\n⏳ I'll wait 10 minutes for the code. Changed your mind? Send nothing and everything stays as it is. A fresh link: /relogin.",
    'auth.hidden': 'hidden',
    'auth.new_login': 'the new login',
    'auth.previous_login': 'the previous login',
    'auth.settings': 'the settings',
    'auth.queued': 'The service was restarted; saved requests stay in the queue.',
    'auth.zombie_warn': '\n⚠️ {where} still holds {zombies} — the old token overrides the new login (the bot will get 401). Delete that line and restart me.',
    'auth.restored': '✅ Claude login restored. ',
    'auth.switched': '✅ Claude account changed: now {who}. ',
    'auth.same_account': '✅ Signed in, but it is the same Claude account ({who}): if its limit is used up, replies follow after the reset. ',
    'auth.unverified': '✅ Signed in to Claude, but I could not check which account it is, so a pause for the limit, if there was one, stays until the reset. ',
    'auth.switched_elsewhere': '✅ The Claude account was already changed another way: now {who}. ',
    'auth.restored_elsewhere': '✅ The Claude login was already restored another way. ',
    'auth.queue_unchecked': '⚠️ Login restored, but the queue still needs a check. Requests are saved.',
    'auth.transport_failed': '⚠️ The Claude login is restored, but the Telegram channel did not start after two safe restarts. The recovery is not marked complete — the channel needs a check.',
    'auth.code_rejected': "❌ The code did not work (or came with extra text). Write /relogin and I'll send a fresh link; we'll try again.",
    'auth.code_rejected_switch': "❌ The code did not work (or came with extra text). I stay on {who}. Write /relogin and I'll send a fresh link; we'll try again.",
    'auth.renew_link': "🔐 Sign in to the same Claude account{current}. Choose a different one only if you want to switch accounts.\n\n{url}\n\nCopy the code from the page and send just the code here in one message. I’ll wait 10 minutes. If you need longer, tap /relogin and I’ll send a new link.",
    'auth.renewed': "✅ You’re signed in to Claude again. ",
})
# The status a chat sees while the native session compacts (tg-compaction-notice). One agent's Polish team
# had the kit text translated by hand on 25.09.2026; the profile now says it.
RUSSIAN_NOTICES["compaction.notice"] = "Секундочку, сейчас сжимаю контекст разговора. После этого продолжу задачу."
POLISH_NOTICES["compaction.notice"] = "Chwileczkę, porządkuję pamięć rozmowy. Zaraz wracam do zadania."
ENGLISH_NOTICES["compaction.notice"] = "One moment, I'm compacting our conversation. I'll continue the task right after."
# The bot's command menu (set-tg-commands; the receiver publishes the same texts on every start). One agent,
# 31.10.2026: his Russian agent showed the Ukrainian menu.
RUSSIAN_NOTICES.update({
    "menu.fix": "Перезапустить, если бот молчит",
    "menu.relogin": "Войти в Claude заново",
    "menu.health": "Проверить связь с Telegram",
    "menu.unstick": "Разблокировать запрос в этом чате",
    "menu.restart": "Обычный перезапуск бота",
})
POLISH_NOTICES.update({
    "menu.fix": "Bot nie odpowiada — uruchom ponownie",
    "menu.relogin": "Zaloguj się ponownie do Claude",
    "menu.health": "Sprawdź połączenie z Telegramem",
    "menu.unstick": "Odblokuj prośbę w tym czacie",
    "menu.restart": "Uruchom bota ponownie",
})
ENGLISH_NOTICES.update({
    "menu.fix": "Restart if the bot stops replying",
    "menu.relogin": "Sign in to Claude again",
    "menu.health": "Check the Telegram connection",
    "menu.unstick": "Unblock a request in this chat",
    "menu.restart": "Restart the bot normally",
})
# agent-rules: one conversation's rules too long to pass on whole (a hand-edited set); {size} is filled in.
# Google Chat as a second window of the agent (modules/google-chat).
RUSSIAN_NOTICES.update({
    "google-chat.linked": "Готово: теперь я и здесь. Память, доступы и задачи те же, что в Telegram. Пиши как обычно.",
    "google-chat.waiting": "Доступа ко мне пока нет. Просьба уже у владельца. Как только доступ откроют, напиши мне ещё раз.",
    "google-chat.stranger": "В Google Chat мне пишет {who}, доступа пока нет. Открыть? Напиши роль: сотрудник или суперадмин. Номер для доступа: {id}",
    "google-chat.lost": "Google Chat не отвечает ({error}): туда я сейчас не пишу и оттуда не слышу. Telegram работает как всегда. Напиши «проверь Google Chat», и я найду причину.",
})
POLISH_NOTICES.update({
    "google-chat.linked": "Gotowe: teraz jestem też tutaj. Pamięć, dostępy i zadania są te same co w Telegramie. Pisz jak zwykle.",
    "google-chat.waiting": "Nie masz jeszcze do mnie dostępu. Prośba jest już u właściciela. Gdy dostęp zostanie otwarty, napisz do mnie ponownie.",
    "google-chat.stranger": "W Google Chat pisze do mnie {who}, dostępu jeszcze nie ma. Otworzyć? Podaj rolę: pracownik czy superadmin. Numer do dostępu: {id}",
    "google-chat.lost": "Google Chat nie odpowiada ({error}): teraz tam nie piszę i niczego stamtąd nie słyszę. Telegram działa jak zawsze. Napisz «sprawdź Google Chat», a znajdę przyczynę.",
})
ENGLISH_NOTICES.update({
    "google-chat.linked": "Done: I'm here too now. The same memory, access and tasks as in Telegram. Write as usual.",
    "google-chat.waiting": "You don't have access to me yet. The owner already has your request. Once it's open, write to me again.",
    "google-chat.stranger": "{who} is writing to me in Google Chat and has no access yet. Open it? Name the role: employee or superadmin. Number for access: {id}",
    "google-chat.lost": "Google Chat does not answer ({error}): I can't write there or hear anything from it now. Telegram works as always. Write \"check Google Chat\" and I'll find the cause.",
})

RUSSIAN_NOTICES["rules.overflow"] = ("⚠️ Правила одной из бесед агента слишком длинные, чтобы передать их целиком ({size} знаков). "
                                     "Агент читает их из файла. Разделите эти правила: часть процедур можно перенести в навыки.")
POLISH_NOTICES["rules.overflow"] = ("⚠️ Zasady jednej z rozmów agenta są zbyt długie, by przekazać je w całości ({size} znaków). "
                                    "Agent czyta je z pliku. Podziel te zasady: część procedur można przenieść do umiejętności.")
ENGLISH_NOTICES["rules.overflow"] = ("⚠️ The rules of one of the agent's conversations are too long to pass on whole ({size} characters). "
                                     "The agent reads them from a file. Split these rules: some procedures can move into skills.")
# Owner, 02.11.2026 (one agent, «полностью на русский»): the last kit texts that only spoke Ukrainian —
# health alerts, the /unstick and /relogin answers, the GitHub backup dialog and the scheduler's
# topic notices. Each entry is (ru, pl, en); the Ukrainian copy stays at its call site.
_LATER_NOTICES = {
    "calendar.today": ("Доброе утро! Вот план на сегодня.", "Dzień dobry! Oto plan na dziś.",
                       "Good morning! Here’s today’s schedule."),
    "calendar.empty": ("Доброе утро! Сегодня в календаре нет событий.", "Dzień dobry! Na dziś nie ma wydarzeń.",
                       "Good morning! There are no events on your calendar today."),
    "calendar.all_day": ("весь день", "cały dzień", "all day"),
    "calendar.reminder": ("Через 15 минут", "Za 15 minut", "In 15 minutes"),
    "calendar.upcoming": ("Напомню за 15 минут до начала.", "Przypomnę 15 minut przed rozpoczęciem.",
                          "I’ll remind you 15 minutes before the start."),
    "calendar.missing": ("Не удалось прочитать календарь. На сервере нет gcalcli.",
                         "Nie można odczytać kalendarza. Na serwerze brakuje gcalcli.",
                         "I couldn’t read the calendar because gcalcli isn’t installed on the server."),
    "calendar.failed": ("Не удалось прочитать календарь. Проверь доступ через gcalcli list.",
                        "Nie można odczytać kalendarza. Sprawdź dostęp poleceniem gcalcli list.",
                        "I couldn’t read the calendar. Check access with gcalcli list."),
    "calendar.fallback": (
        "ℹ️ Руководитель ещё не нажал /start в этом боте, поэтому план дня и напоминания приходят тебе.",
        "ℹ️ Przełożony nie wybrał jeszcze /start w tym bocie, więc plan dnia i przypomnienia trafiają do Ciebie.",
        "ℹ️ The manager hasn’t pressed /start in this bot yet, so you’ll receive the schedule and reminders."),
    "health.prefix": ("🚨 {agent}, проверка состояния: ", "🚨 {agent}, kontrola stanu: ", "🚨 {agent}, health check: "),
    "health.subscription": (
        "Claude Code недоступен для аккаунта Claude, под которым я работаю. Владельцу аккаунта: проверь подписку на "
        "claude.ai → Settings → Billing. Если подписка активна, а аккаунт принадлежит компании, попроси администратора "
        "компании включить доступ к Claude Code. Как только доступ вернётся, я заработаю сам; чтобы войти другим "
        "аккаунтом, напиши /relogin.",
        "Claude Code jest niedostępny dla konta Claude, na którym pracuję. Właściciel konta: sprawdź subskrypcję na "
        "claude.ai → Settings → Billing. Jeśli subskrypcja jest aktywna, a konto należy do firmy, poproś administratora "
        "firmy o włączenie dostępu do Claude Code. Gdy dostęp wróci, zacznę działać sam; aby zalogować się innym kontem, "
        "napisz /relogin.",
        "Claude Code is unavailable for the Claude account I run on. Account owner: check the subscription at "
        "claude.ai → Settings → Billing. If the subscription is active and the account belongs to a company, ask the "
        "company admin to enable Claude Code access. As soon as access is back I'll start working by myself; to sign in "
        "with another account, send /relogin."),
    "health.on_hold": (
        "Аккаунт Claude, под которым я работаю, приостановлен. Владельцу аккаунта: проверь почту от Anthropic и "
        "состояние аккаунта на claude.ai.",
        "Konto Claude, na którym pracuję, zostało zawieszone. Właściciel konta: sprawdź pocztę od Anthropic i stan "
        "konta na claude.ai.",
        "The Claude account I run on is suspended. Account owner: check your email from Anthropic and the account "
        "status at claude.ai."),
    "health.verification": (
        "Claude просит подтвердить аккаунт, под которым я работаю. Владельцу аккаунта: войди на claude.ai, пройди "
        "проверку, потом напиши мне /relogin.",
        "Claude prosi o potwierdzenie konta, na którym pracuję. Właściciel konta: zaloguj się na claude.ai, przejdź "
        "weryfikację, a potem napisz mi /relogin.",
        "Claude asks to verify the account I run on. Account owner: sign in at claude.ai, complete the verification, "
        "then send me /relogin."),
    "health.billing": (
        "На аккаунте Claude закончились средства. Владельцу аккаунта: пополни баланс в настройках Claude на claude.ai.",
        "Na koncie Claude skończyły się środki. Właściciel konta: doładuj saldo w ustawieniach Claude na claude.ai.",
        "The Claude account is out of credit. Account owner: top up the balance in the Claude settings at claude.ai."),
    "health.logged_out": (
        "Меня разлогинило. Напиши /relogin — я пришлю ссылку для входа.",
        "Zostałem wylogowany. Napisz /relogin — wyślę link do logowania.",
        "I've been signed out. Send /relogin and I'll send a sign-in link."),
    "health.model": (
        "Модель{model} из моих настроек недоступна для этого аккаунта. Напиши нам — нужно сменить модель.",
        "Model{model} z moich ustawień jest niedostępny dla tego konta. Napisz do nas — trzeba zmienić model.",
        "The model{model} in my settings is not available for this account. Write to us — the model has to be changed."),
    "health.refused": (
        "Claude отклоняет мои запросы, и перезапуск не помогает. Напиши нам — это нужно посмотреть руками.",
        "Claude odrzuca moje zapytania, a restart nie pomaga. Napisz do nas — trzeba to sprawdzić ręcznie.",
        "Claude is refusing my requests and a restart doesn't help. Write to us — this needs a hands-on look."),
    "health.limit": (
        "Упёрся в лимит аккаунта. Когда он сбросится, смогу отвечать снова.",
        "Wyczerpałem limit konta. Sam się odnowi i znów będę odpowiadać.",
        "The account limit has been reached. I can reply again when it resets."),
    "health.relogin_needed": (
        "Меня разлогинило — нужен новый вход. Напиши /relogin, и я пришлю ссылку.",
        "Zostałem wylogowany — potrzebne jest ponowne logowanie. Napisz /relogin, a wyślę link.",
        "I've been signed out — a new sign-in is needed. Send /relogin and I'll send a link."),
    "health.login_ending": (
        "Привет! Примерно раз в месяц Claude просит войти заново. В этот раз лучше сделать это не позднее {when}, чтобы мы могли работать без перерыва.\n\nКогда будет удобно, нажми /relogin. Я пришлю ссылку. Войди в тот же аккаунт Claude и отправь мне код со страницы.",
        "Cześć! Mniej więcej raz w miesiącu Claude prosi o ponowne logowanie. Tym razem zaloguj się najpóźniej {when}, żebyśmy mogli pracować bez przerwy.\n\nGdy masz chwilę, kliknij /relogin. Wyślę Ci link. Zaloguj się na to samo konto Claude i prześlij mi kod ze strony.",
        "Hi! Claude asks you to sign in again about once a month. This time, please sign in by {when} so we can keep working without a break.\n\nWhen you have a moment, tap /relogin. I’ll send you a link. Sign in to the same Claude account and send me the code from the page."),
    "health.login_today": (
        "Привет! Чтобы мы могли работать без перерыва, лучше снова войти в Claude уже сегодня.\n\nКогда будет удобно, нажми /relogin. Я пришлю ссылку. Войди в тот же аккаунт Claude и отправь мне код со страницы.",
        "Cześć! Zaloguj się ponownie do Claude najlepiej już dzisiaj, żebyśmy mogli pracować bez przerwy.\n\nGdy masz chwilę, kliknij /relogin. Wyślę Ci link. Zaloguj się na to samo konto Claude i prześlij mi kod ze strony.",
        "Hi! Please sign in to Claude again today so we can keep working without a break.\n\nWhen you have a moment, tap /relogin. I’ll send you a link. Sign in to the same Claude account and send me the code from the page."),
    "health.anthropic_down": (
        "Это сбой на стороне Anthropic, не у меня: модели отвечают ошибкой. Я вернусь сам, когда их починят — статус "
        "на status.anthropic.com.",
        "To awaria po stronie Anthropic, nie u mnie: modele odpowiadają błędem. Wrócę sam, gdy je naprawią — status na "
        "status.anthropic.com.",
        "This is an outage on Anthropic's side, not mine: the models answer with an error. I'll be back by myself once "
        "they fix it — status at status.anthropic.com."),
    "health.lost_turn": (
        "Вход и лимит в порядке — похоже, потерялся ход. Напиши /unstick: запрос сохранён, я возьму его снова, "
        "пересылать не нужно.",
        "Logowanie i limit są w porządku — wygląda na to, że zgubił się krok. Napisz /unstick: zapytanie jest zapisane, "
        "podejmę je ponownie, nie trzeba go przesyłać.",
        "Sign-in and limit are fine — a turn seems to have got lost. Send /unstick: the request is saved, I'll pick it "
        "up again, no need to resend it."),
    "health.crash_stopped": (
        "Я падаю сразу после запуска ({count} раз за 10 мин), поэтому остановился, чтобы не крутиться в сбоях. "
        "Напиши нам — это нужно посмотреть руками.",
        "Padam zaraz po uruchomieniu ({count} razy w 10 min), więc się zatrzymałem, żeby nie kręcić się w awariach. "
        "Napisz do nas — trzeba to sprawdzić ręcznie.",
        "I crash right after starting ({count} times in 10 min), so I stopped myself instead of looping through "
        "failures. Write to us — this needs a hands-on look."),
    "health.crash_running": (
        "Я падаю сразу после запуска ({count} раз за 10 мин) и не смог сам остановиться. Напиши нам — это нужно "
        "посмотреть руками.",
        "Padam zaraz po uruchomieniu ({count} razy w 10 min) i nie udało mi się samemu zatrzymać. Napisz do nas — "
        "trzeba to sprawdzić ręcznie.",
        "I crash right after starting ({count} times in 10 min) and could not stop myself. Write to us — this needs a "
        "hands-on look."),
    "health.browser_down": (
        "Браузер не работает уже полчаса, и перезапуск не помогает. Напиши нам — это нужно смотреть руками.",
        "Przeglądarka nie działa od pół godziny, a restart nie pomaga. Napisz do nas — trzeba to sprawdzić ręcznie.",
        "The browser has been down for half an hour and a restart doesn't help. Write to us — this needs a hands-on "
        "look."),
    "health.malformed_tool": (
        "Я не смог сам восстановиться после сбоя. Напиши нам — это нужно посмотреть руками.",
        "Nie udało mi się samemu podnieść po awarii. Napisz do nas — trzeba to sprawdzić ręcznie.",
        "I could not recover from a failure by myself. Write to us — this needs a hands-on look."),
    "health.service_down": (
        "Я не могу запуститься уже несколько минут, и автоматический старт не помогает. Напиши нам.",
        "Od kilku minut nie mogę się uruchomić, a automatyczny start nie pomaga. Napisz do nas.",
        "I haven't been able to start for several minutes and the automatic start doesn't help. Write to us."),
    "health.limit_watch_silent": (
        "Моя проверка лимитов Claude не работает уже {minutes} мин. Пока она молчит, я могу замолчать, когда "
        "закончится лимит, и никто не узнает почему. Напиши нам.",
        "Moje sprawdzanie limitów Claude nie działa od {minutes} min. Dopóki milczy, mogę ucichnąć, gdy skończy się "
        "limit, i nikt nie będzie wiedział dlaczego. Napisz do nas.",
        "My Claude limit check has not been working for {minutes} min. While it is silent, I may go quiet when the "
        "limit runs out and nobody will know why. Write to us."),
    "health.low_disk": (
        "На сервере заканчивается место (свободно {pct}%). Когда оно закончится, я перестану работать. Напиши нам — "
        "нужно почистить сервер.",
        "Na serwerze kończy się miejsce (wolne {pct}%). Gdy się skończy, przestanę działać. Napisz do nas — trzeba "
        "wyczyścić serwer.",
        "The server is running out of disk space ({pct}% free). When it runs out, I'll stop working. Write to us — the "
        "server needs cleaning."),
    "health.whatsapp_unlinked": (
        "WhatsApp отвязал сервер: сообщения WhatsApp сейчас не читаются и не отправляются. Чтобы привязать снова, "
        "напиши мне «привяжи WhatsApp».",
        "WhatsApp odłączył serwer: wiadomości WhatsApp nie są teraz czytane ani wysyłane. Aby połączyć ponownie, "
        "napisz mi «połącz WhatsApp».",
        "WhatsApp unlinked the server: WhatsApp messages are not being read or sent right now. To link it again, send "
        "me «link WhatsApp»."),
    "health.whatsapp_offline": (
        "WhatsApp на этом сервере без связи уже {minutes} мин: сообщения WhatsApp сейчас не читаются и не "
        "отправляются. Привязка цела. Напиши нам — это нужно посмотреть.",
        "WhatsApp na tym serwerze nie ma połączenia od {minutes} min: wiadomości WhatsApp nie są teraz czytane ani "
        "wysyłane. Powiązanie jest całe. Napisz do nas — trzeba to sprawdzić.",
        "WhatsApp on this server has had no connection for {minutes} min: WhatsApp messages are not being read or sent "
        "right now. The link is intact. Write to us — this needs a look."),
    "health.answered_unsettled": (
        "Я ответил на сообщение, но очередь не освободилась уже {minutes} мин, и следующие сообщения ждут. Напиши нам — "
        "нужно проверить доставку (код {code}).",
        "Odpowiedziałem na wiadomość, ale kolejka nie zwolniła się od {minutes} min i kolejne wiadomości czekają. "
        "Napisz do nas — trzeba sprawdzić dostarczenie (kod {code}).",
        "I answered a message, but the queue has not cleared for {minutes} min and the next messages are waiting. "
        "Write to us — the delivery needs checking (code {code})."),
    "health.corporate_paused": (
        "⏸ Сотрудникам я не отвечаю уже ~{minutes} мин: корпоративный режим на паузе ({reason}). Твой чат работает. "
        "Напиши мне «восстанови корпоративный приёмник».",
        "⏸ Pracownikom nie odpowiadam od ~{minutes} min: tryb firmowy jest wstrzymany ({reason}). Twój czat działa. "
        "Napisz mi «przywróć odbiornik firmowy».",
        "⏸ I haven't answered employees for ~{minutes} min: company mode is paused ({reason}). Your chat works. Send "
        "me «restore the company receiver»."),
    "health.pause_auth": ("слетел вход в Claude", "wylogowało z Claude", "the Claude sign-in dropped"),
    "health.pause_startup": ("не удалось запуститься", "nie udało się uruchomić", "it failed to start"),
    "health.pause_manual": ("поставлен вручную", "wstrzymano ręcznie", "paused by hand"),
    "health.pause_other": ("причина: {reason}", "przyczyna: {reason}", "reason: {reason}"),
    "health.pause_unknown": ("неизвестна", "nieznana", "unknown"),
    "health.corporate_unavailable": (
        "⚠️ За 15 мин я {count} раз ответил гостям и группам «Корпоративный режим временно недоступен», хотя он у тебя "
        "не включён, так что они остаются без ответа. Напиши мне «проверь корпоративное состояние» или нам.",
        "⚠️ W ciągu 15 min {count} razy odpowiedziałem gościom i grupom «Tryb firmowy jest chwilowo niedostępny», "
        "chociaż nie masz go włączonego, więc zostają bez odpowiedzi. Napisz mi «sprawdź stan trybu firmowego» albo do "
        "nas.",
        "⚠️ In 15 min I replied «Company mode is temporarily unavailable» to guests and groups {count} times, although "
        "you don't have it enabled, so they are left without an answer. Send me «check the company state» or write to "
        "us."),
    "health.stuck": (
        "Не отвечаю на сообщение уже {minutes} мин. {verdict}",
        "Od {minutes} min nie odpowiadam na wiadomość. {verdict}",
        "I haven't answered a message for {minutes} min. {verdict}"),
    "health.api_error": ("Я не могу отвечать: {problem}", "Nie mogę odpowiadać: {problem}", "I can't answer: {problem}"),
    "health.api_error_restarted": (
        "Я не могу отвечать: {problem} Перезапуск не помог.",
        "Nie mogę odpowiadać: {problem} Restart nie pomógł.",
        "I can't answer: {problem} A restart didn't help."),
    "health.vault_sync": (
        "новые изменения заметок не попадают в историю изменений и резервную копию с {since} UTC: автосохранение не "
        "проходит, потому что {why}.{place} Заметки на сервере на месте. Напиши нам — это нужно починить.",
        "nowe zmiany notatek nie trafiają do historii zmian ani do kopii zapasowej od {since} UTC: automatyczny zapis "
        "nie przechodzi, bo {why}.{place} Notatki na serwerze są na miejscu. Napisz do nas — trzeba to naprawić.",
        "new note changes have not reached the change history or the backup since {since} UTC: autosave fails because "
        "{why}.{place} The notes on the server are intact. Write to us — this needs fixing."),
    "health.vault_secret": (
        "в заметках попалось что-то похожее на ключ доступа",
        "w notatkach trafiło się coś podobnego do klucza dostępu",
        "something resembling an access key turned up in the notes"),
    "health.vault_unverifiable": (
        "историю заметок не удаётся проверить (бывает из-за файла больше 100 МБ)",
        "historii notatek nie da się sprawdzić (zdarza się przez plik większy niż 100 MB)",
        "the note history cannot be checked (this happens with a file over 100 MB)"),
    "health.vault_dirty": (
        "в git остались незавершённые изменения", "w git zostały niedokończone zmiany",
        "unfinished changes are left in git"),
    "health.vault_where": (" Где: {places}.", " Gdzie: {places}.", " Where: {places}."),
    "health.vault_in": (" в ", " w ", " in "),
    "unstick.updating": (
        "🛠 Сейчас идёт обновление — перезапускать меня именно сейчас опасно, это прервёт его на полпути. Напиши ещё "
        "раз через несколько минут.",
        "🛠 Trwa teraz aktualizacja — restartowanie mnie właśnie teraz jest niebezpieczne, przerwie ją w połowie. "
        "Napisz ponownie za kilka minut.",
        "🛠 An update is running right now — restarting me now is unsafe, it would cut the update off halfway. Send it "
        "again in a few minutes."),
    "unstick.hold_loops": (
        "Автоперезапуски выключены на {minutes} мин — проверка состояния перезапускала меня {loops} раз за 10 минут, "
        "именно это и мешало.",
        "Automatyczne restarty wyłączone na {minutes} min — kontrola stanu restartowała mnie {loops} razy w 10 minut i "
        "właśnie to przeszkadzało.",
        "Automatic restarts are off for {minutes} min — the health check restarted me {loops} times in 10 minutes, and "
        "that is exactly what got in the way."),
    "unstick.hold": (
        "Автоперезапуски выключены на {minutes} мин, чтобы ничего не мешало.",
        "Automatyczne restarty wyłączone na {minutes} min, żeby nic nie przeszkadzało.",
        "Automatic restarts are off for {minutes} min so nothing gets in the way."),
    "unstick.restart_failed": (
        "🛠 Принято, но я не смог перезапуститься. Твои запросы сохранены. Напиши нам — это нужно посмотреть.",
        "🛠 Przyjęte, ale nie udało mi się zrestartować. Twoje zapytania są zapisane. Napisz do nas — trzeba to "
        "sprawdzić.",
        "🛠 Got it, but I couldn't restart. Your requests are saved. Write to us — this needs a look."),
    "unstick.restarted": (
        "🔄 Принято. Служба перезапущена один раз.", "🔄 Przyjęte. Usługa została zrestartowana raz.",
        "🔄 Got it. The service was restarted once."),
    "unstick.unstuck": (
        "🛠 Принято. {verdict} Служба перезапущена один раз — сохранённые запросы остаются в очереди.",
        "🛠 Przyjęte. {verdict} Usługa została zrestartowana raz — zapisane zapytania zostają w kolejce.",
        "🛠 Got it. {verdict} The service was restarted once — saved requests stay in the queue."),
    "relogin.superseded": (
        "⚠️ Одновременно пришёл запрос на вход из другого разрешённого чата. Запускаю одну новую ссылку там; повтори "
        "/relogin позже, если нужна отдельная ссылка.",
        "⚠️ Jednocześnie przyszła prośba o logowanie z innego dozwolonego czatu. Uruchamiam jeden nowy link tam; powtórz "
        "/relogin później, jeśli potrzebujesz osobnego linku.",
        "⚠️ A sign-in request came from another allowed chat at the same time. I'm starting one new link there; repeat "
        "/relogin later if you need a separate link."),
    "relogin.starting": (
        "🔄 Начинаю повторный вход.",
        "🔄 Przyjęto prośbę o ponowne logowanie.",
        "🔄 Received your request to sign in again."),
    "relogin.busy": (
        "Ещё завершается предыдущий вход. Новая ссылка ещё не готова. Повтори /relogin через минуту.",
        "Poprzednie logowanie nadal trwa. Nowy link nie jest jeszcze gotowy. Powtórz /relogin za minutę.",
        "The previous sign-in is still in progress. No new link was created. Try /relogin again in a minute."),
    "relogin.unavailable": (
        "Не удалось начать вход. Новая ссылка не отправлена. Повтори /relogin через минуту.",
        "Nie udało się rozpocząć logowania. Nowy link nie został wysłany. Powtórz /relogin za minutę.",
        "I couldn’t start sign-in. I didn’t send a new link. Try /relogin again in a minute."),
    "schedule.topic_refused": (
        "⚠️ Не удалось доставить запланированное сообщение в тему {thread} (задача {task}). Telegram отклонил его. В "
        "общий чат сообщение не отправлялось; проверь тему и задачу.",
        "⚠️ Nie udało się dostarczyć zaplanowanej wiadomości do wątku {thread} (zadanie {task}). Telegram ją odrzucił. "
        "Do czatu ogólnego wiadomość nie została wysłana; sprawdź wątek i zadanie.",
        "⚠️ A scheduled message could not be delivered to topic {thread} (task {task}). Telegram refused it. It was not "
        "sent to the general chat; check the topic and the task."),
    "schedule.topic_unconfirmed": (
        "⚠️ Не удалось подтвердить доставку запланированного сообщения в тему {thread} (задача {task}). Оно могло "
        "дойти, поэтому автоматически повторять не буду, чтобы не создать дубль. В общий чат его не пересылали; "
        "проверь тему и задачу.",
        "⚠️ Nie udało się potwierdzić dostarczenia zaplanowanej wiadomości do wątku {thread} (zadanie {task}). Mogła "
        "dotrzeć, więc nie powtórzę jej automatycznie, żeby nie zrobić duplikatu. Do czatu ogólnego jej nie przesłano; "
        "sprawdź wątek i zadanie.",
        "⚠️ Delivery of a scheduled message to topic {thread} (task {task}) could not be confirmed. It may have arrived, "
        "so I won't repeat it automatically to avoid a duplicate. It was not forwarded to the general chat; check the "
        "topic and the task."),
    "schedule.unapproved": (
        "⚠️ Автоматическая задача «{task}» ещё не выполнена: нужно обновить доступ Claude для планировщика. Повторю, "
        "как только доступ обновится.",
        "⚠️ Zadanie automatyczne «{task}» nie zostało jeszcze wykonane: trzeba odnowić dostęp Claude dla harmonogramu. "
        "Powtórzę, gdy tylko dostęp zostanie odnowiony.",
        "⚠️ The automatic task «{task}» has not run yet: the scheduler's Claude access needs renewing. I'll retry as "
        "soon as the access is renewed."),
    "backup.auto_failed": (
        "Автоматический полный бекап в GitHub не удалось завершить. {prior}Напиши мне «проверь бекап»: проверим доступ "
        "к приватному репозиторию, срок действия токена и свободное место.",
        "Nie udało się dokończyć automatycznego pełnego backupu w GitHub. {prior}Napisz mi «sprawdź backup»: sprawdzimy "
        "dostęp do prywatnego repozytorium, ważność tokena i wolne miejsce.",
        "The automatic full GitHub backup could not be completed. {prior}Send me «check backup»: we'll check access to "
        "the private repository, the token's expiry and free space."),
    "backup.prior_kept": (
        "Предыдущая успешная копия сохранена. ", "Poprzednia udana kopia jest zachowana. ",
        "The previous successful backup is kept. "),
    "backup.no_prior": (
        "Первая успешная копия ещё не создана. ", "Pierwsza udana kopia nie została jeszcze utworzona. ",
        "No successful backup has been made yet. "),
    "backup.chat_code_accepted": (
        "Telegram принял отдельное сообщение с кодом для этого чата. Открой его и подтверди вход на странице GitHub. Новый код не нужен.",
        "Telegram przyjął osobną wiadomość z kodem dla tego czatu. Otwórz ją i potwierdź logowanie na stronie GitHub. Nowy kod nie jest potrzebny.",
        "Telegram accepted a separate message with the code for this chat. Open it and confirm sign-in on GitHub. You don't need a new code."),
    "backup.chat_code_pending": (
        "Вход в GitHub уже начат. Жду подтверждения отправки кода от Telegram. Повторно запускать вход не нужно.",
        "Logowanie do GitHub już trwa. Czekam na potwierdzenie wysłania kodu przez Telegram. Nie trzeba zaczynać od nowa.",
        "GitHub sign-in has started. I'm waiting for Telegram to confirm the message with the code. No need to start again."),
    "backup.chat_login_retry": (
        "Telegram пока не подтвердил отправку кода. Повторно отправляю то же сообщение. Новый вход не нужен.",
        "Telegram jeszcze nie potwierdził wysłania kodu. Wysyłam tę samą wiadomość ponownie. Nie trzeba zaczynać logowania od nowa.",
        "Telegram hasn't confirmed the code message yet. I'm retrying the same message. No need to start another sign-in."),
    "backup.chat_code_closed": (
        "Telegram не подтвердил отправку кода. Эта попытка входа в GitHub закрыта. Можно начать новую.",
        "Telegram nie potwierdził wysłania kodu. Ta próba logowania do GitHub została zamknięta. Możesz zacząć nową.",
        "Telegram didn't confirm the code message. This GitHub sign-in attempt is closed. You can start a new one."),
    "backup.chat_code_unconfirmed": (
        "Telegram не подтвердил отправку кода. Пока неизвестно, завершилась ли эта попытка входа в GitHub. Не запускай вторую.",
        "Telegram nie potwierdził wysłania kodu. Jeszcze nie wiadomo, czy ta próba logowania do GitHub się zakończyła. Nie rozpoczynaj kolejnej.",
        "Telegram didn't confirm the code message. I can't yet confirm whether this GitHub sign-in attempt ended. Don't start another one yet."),
    "backup.chat_login_complete": (
        "GitHub подключён. Код больше не нужен. Готовность резервной копии проверим отдельно.",
        "GitHub jest połączony. Kod nie jest już potrzebny. Sprawdzimy osobno, czy kopia zapasowa jest gotowa.",
        "GitHub is connected. You no longer need the code. We'll check the backup itself separately."),
    "backup.chat_login_cancelled": (
        "Эта попытка входа в GitHub отменена.",
        "Ta próba logowania do GitHub została anulowana.",
        "This GitHub sign-in attempt was cancelled."),
    "backup.progress_running": (
        "Копия ещё создаётся. Загрузка пока не подтверждена.",
        "Trwa tworzenie kopii. Przesłanie nie jest jeszcze potwierdzone.",
        "A backup is in progress. The upload has yet to be verified."),
    "backup.progress_signin": (
        "Вход в GitHub запрошен. Подтверждения отправки кода нет. Если код уже в чате, введи его на https://github.com/login/device.",
        "Poproszono o zalogowanie do GitHub. Brak potwierdzenia wysłania kodu. Jeśli jest już na czacie, wpisz go na https://github.com/login/device.",
        "A GitHub sign-in was requested. Code delivery is unconfirmed. If the code is already in this chat, enter it at https://github.com/login/device."),
    "backup.progress_key": (
        "GitHub подключён. Сохрани файл ключа восстановления отдельно от сервера и сообщи, когда сохранишь.",
        "Połączono z GitHub. Zapisz plik klucza odzyskiwania poza serwerem i potwierdź zapis.",
        "GitHub is connected. Save the recovery key file outside this server and confirm when it is saved."),
    "backup.progress_file": (
        "GitHub подключён. Передача ключа пока не подтверждена. Продолжи настройку, чтобы получить файл.",
        "Połączono z GitHub. Brak potwierdzenia wysłania klucza. Kontynuuj konfigurację, aby otrzymać plik.",
        "GitHub is connected. Key delivery is unconfirmed. Resume setup to receive the file."),
    "backup.progress_repo": (
        "Для ручного подключения нужна ссылка на приватный репозиторий.",
        "Do ręcznego połączenia potrzebny jest link do prywatnego repozytorium.",
        "Manual setup needs a private repository link."),
    "backup.progress_token": (
        "Для выбранного ручного подключения ожидаю токен этого репозитория.",
        "Wybrano ręczną konfigurację. Czekam na token dla tego repozytorium.",
        "Manual setup is waiting for a token scoped to this repository."),
    "backup.progress_interrupted": (
        "Последняя попытка прервалась. Новая копия не подтверждена. Перед повтором нужно проверить причину.",
        "Ostatnia próba została przerwana. Brak potwierdzenia nowej kopii. Przed kolejną próbą sprawdź przyczynę.",
        "The last attempt was interrupted. The new backup is unverified. Check the cause before retrying."),
    "backup.progress_off": (
        "Резервное копирование ещё не подключено.",
        "Kopie zapasowe nie są jeszcze skonfigurowane.",
        "Backups have yet to be set up."),
    "backup.progress_ready": (
        "Доступ настроен. Автоматическое копирование ещё не включено.",
        "Dostęp jest skonfigurowany. Automatyczne kopie są jeszcze wyłączone.",
        "Access is configured. Automatic backups are still off."),
    "backup.progress_timeout": (
        "Время проверки файла истекло. Эта копия не загружена. Входить в GitHub повторно не нужно.",
        "Upłynął czas sprawdzania pliku. Ta kopia nie została przesłana. Ponowne logowanie do GitHub nie jest potrzebne.",
        "A file check timed out. This backup was not uploaded. No new GitHub sign-in is needed."),
    "backup.progress_rejected": (
        "Не удалось безопасно подготовить файл для резервной копии. Загрузка не началась. Входить в GitHub повторно не нужно.",
        "Nie udało się bezpiecznie przygotować pliku do kopii zapasowej. Przesyłanie się nie rozpoczęło. Nie trzeba ponownie logować się do GitHub.",
        "A file could not be prepared safely for backup. The upload did not start. No new GitHub sign-in is needed."),
    "backup.progress_coverage": (
        "В копию попали не все нужные файлы. Загрузка не началась. Причина указана в отчёте о проверке.",
        "W kopii brakuje wymaganych plików. Przesyłanie się nie rozpoczęło. Przyczyna jest podana w raporcie.",
        "Required files are missing from the backup. The upload did not start. The check report explains why."),
    "backup.progress_first_failed": (
        "Последняя попытка завершилась ошибкой. Первая копия ещё не подтверждена.",
        "Ostatnia próba zakończyła się błędem. Brak potwierdzenia pierwszej kopii.",
        "The last attempt failed. The first backup is still unverified."),
    "backup.capture_stopped": (
        "Резервное копирование в GitHub остановилось. {detail} {prior}",
        "Tworzenie kopii na GitHub zostało przerwane. {detail} {prior}",
        "The GitHub backup stopped. {detail} {prior}"),
    "backup.progress_unconfirmed": (
        "Автобэкап включён. Первая копия ещё не подтверждена. Нужно проверить последнюю попытку.",
        "Automatyczne kopie są włączone. Brak potwierdzenia pierwszej kopii. Sprawdź ostatnią próbę.",
        "Automatic backups are enabled. The first backup is unverified. Check the last attempt."),
    "backup.progress_policy": (
        "Предыдущая копия есть. Копия по текущим правилам ещё не подтверждена.",
        "Istnieje poprzednia kopia. Nie potwierdzono jeszcze kopii zgodnej z obecnymi zasadami.",
        "A previous backup exists. A copy under the current policy has yet to be verified."),
    "backup.progress_signup": (
        "Если у тебя ещё нет аккаунта GitHub, зарегистрируйся на https://github.com/signup. После входа я настрою копии в приватном репозитории.",
        "Jeśli nie masz konta GitHub, zarejestruj się na https://github.com/signup. Po zalogowaniu skonfiguruję kopie w prywatnym repozytorium.",
        "If you need a GitHub account, sign up at https://github.com/signup. After sign-in I will set up backups in a private repository."),
    "backup.chat_first_running": (
        "Первая копия ещё создаётся. Сообщу результат после проверки загрузки.",
        "Pierwsza kopia jest jeszcze tworzona. Dam znać o wyniku po sprawdzeniu przesłania.",
        "The first backup is still being made. I'll report the result once the upload is verified."),
    "backup.chat_login_expired": (
        "Время для входа в GitHub истекло.", "Czas na zalogowanie do GitHub minął.",
        "The time to sign in to GitHub has run out."),
    "backup.chat_cli_missing": (
        "На сервере ещё нет GitHub CLI. Нужно обновление установки.",
        "Na serwerze nie ma jeszcze GitHub CLI. Potrzebna jest aktualizacja instalacji.",
        "GitHub CLI is not on the server yet. The installation needs an update."),
    "backup.chat_login_unfinished": (
        "Вход в GitHub не завершён.", "Logowanie do GitHub nie zostało zakończone.",
        "The GitHub sign-in was not completed."),
    "backup.chat_public": (
        "Репозиторий публичный. Выбери Private в GitHub.", "Repozytorium jest publiczne. Wybierz Private w GitHub.",
        "The repository is public. Choose Private in GitHub."),
    "backup.chat_busy": (
        "Сейчас выполняется бекап. Попробуй после его завершения.", "Trwa właśnie backup. Spróbuj po jego zakończeniu.",
        "A backup is running now. Try again after it finishes."),
    "backup.chat_setup_failed": (
        "Не удалось завершить настройку. Проверь адрес приватного репозитория, права и срок действия токена.",
        "Nie udało się dokończyć konfiguracji. Sprawdź adres prywatnego repozytorium oraz uprawnienia i ważność tokena.",
        "The setup could not be completed. Check the private repository's address and the token's permissions and "
        "expiry."),
    "backup.chat_unfinished": (
        "Настройка не завершена.", "Konfiguracja nie została zakończona.", "The setup is not finished."),
    "backup.chat_continue": (
        "{reason} Чтобы продолжить, просто скажи мне.",
        "{reason} Żeby kontynuować, po prostu mi napisz.",
        "{reason} To go on, just tell me."),
    "backup.chat_done": (
        "Готово: первая копия загружена и проверена. Дальше автобекап работает раз в сутки в 22:00 по лиссабонскому "
        "времени и хранит 14 последних копий в приватном репозитории. Ключи доступа к сервисам в копию не входят.",
        "Gotowe: pierwsza kopia przesłana i sprawdzona. Dalej automatyczny backup działa raz na dobę o 22:00 czasu "
        "lizbońskiego i przechowuje 14 ostatnich kopii w prywatnym repozytorium. Klucze dostępu do usług nie trafiają "
        "do kopii.",
        "Done: the first backup is uploaded and verified. From now on the automatic backup runs once a day at 22:00 "
        "Lisbon time and keeps the 14 latest backups in the private repository. Access keys to services are not part "
        "of the backup."),
    "backup.reminder_check": (
        "Свежая резервная копия не подтверждена. Напиши «проверь бэкап», и я проверю последнюю попытку.",
        "Brak potwierdzenia aktualnej kopii zapasowej. Napisz „sprawdź kopię”, a sprawdzę ostatnią próbę.",
        "I couldn't confirm a recent backup. Say “check my backup” and I'll check the last attempt."),
    "backup.chat_unconfirmed": (
        "Первая копия не подтверждена. Настройки сохранены. Попроси меня проверить бекап — посмотрю, что с ним.",
        "Pierwsza kopia nie została potwierdzona. Ustawienia są zapisane. Poproś mnie o sprawdzenie backupu — "
        "zobaczę, co się z nim dzieje.",
        "The first backup is not confirmed. The settings are saved. Ask me to check the backup and I'll see what's "
        "wrong."),
    "backup.chat_token_deleted": (
        "Сообщение с токеном удалено. Настроить бекап может только владелец в своём личном чате.",
        "Wiadomość z tokenem została usunięta. Skonfigurować backup może tylko właściciel w swoim prywatnym czacie.",
        "The message with the token was deleted. Only the owner can set up the backup, in their private chat."),
    "backup.chat_token_not_deleted": (
        "Не удалось удалить сообщение с токеном. Удали его и отзови токен в GitHub. Токен не передан модели и не "
        "использован.",
        "Nie udało się usunąć wiadomości z tokenem. Usuń ją i unieważnij token w GitHub. Token nie trafił do modelu i "
        "nie został użyty.",
        "The message with the token could not be deleted. Delete it and revoke the token in GitHub. The token was not "
        "passed to the model and was not used."),
    "backup.chat_short": (
        "Пришли ссылку или токен отдельным коротким сообщением.", "Wyślij link albo token osobną krótką wiadomością.",
        "Send the link or the token as a separate short message."),
    "backup.chat_closed": (
        "Диалог настройки закрыт. Уже включённый автоматический бекап продолжает работать.",
        "Rozmowa o konfiguracji zamknięta. Włączony już automatyczny backup działa dalej.",
        "The setup dialog is closed. An automatic backup that is already on keeps running."),
    "backup.chat_token_kept": (
        "Не удалось удалить сообщение с токеном. Удали его и отзови этот токен в GitHub. Новый пришли после повторного "
        "подключения.",
        "Nie udało się usunąć wiadomości z tokenem. Usuń ją i unieważnij ten token w GitHub. Nowy wyślij po ponownym "
        "podłączeniu.",
        "The message with the token could not be deleted. Delete it and revoke this token in GitHub. Send a new one "
        "after connecting again."),
    "backup.chat_token_unused": (
        "Токен не использован, сообщение удалено. Сначала скажи мне, что подключаем бекап вручную, и пришли адрес "
        "приватного репозитория.",
        "Token nie został użyty, wiadomość usunięta. Najpierw powiedz mi, że podłączamy backup ręcznie, i wyślij "
        "adres prywatnego repozytorium.",
        "The token was not used and the message was deleted. First tell me we're connecting the backup manually, "
        "then send the private repository's address."),
    "backup.chat_access_ok": (
        "Доступ проверен. Скажи — и я запущу первую копию и расписание.",
        "Dostęp sprawdzony. Daj znać, a uruchomię pierwszą kopię i harmonogram.",
        "Access verified. Tell me and I'll start the first backup and the schedule."),
    "backup.chat_save_key": (
        "Доступ к приватному репозиторию проверен. Сохрани этот файл ключа на своём компьютере или в менеджере "
        "паролей. Он нужен для восстановления после потери сервера. Когда сохранишь — напиши мне.",
        "Dostęp do prywatnego repozytorium sprawdzony. Zapisz ten plik klucza na swoim komputerze albo w menedżerze "
        "haseł. Jest potrzebny do odtworzenia po utracie serwera. Kiedy go zapiszesz — napisz mi.",
        "Access to the private repository verified. Save this key file on your computer or in a password manager. "
        "You'll need it to restore after losing the server. Once it's saved, tell me."),
    "backup.chat_wait_github": (
        "Жду подтверждения входа на странице GitHub. Если передумаешь — скажи, и я закрою настройку.",
        "Czekam na potwierdzenie logowania na stronie GitHub. Jeśli się rozmyślisz — powiedz, a zamknę konfigurację.",
        "Waiting for the sign-in confirmation on the GitHub page. If you change your mind, tell me and I'll close "
        "the setup."),
    "backup.chat_key_saved": (
        "Ключ сохранён. Запускаю первую копию и автоматический бекап. Сообщу результат после проверки загрузки.",
        "Klucz zapisany. Uruchamiam pierwszą kopię i automatyczny backup. Dam znać o wyniku po sprawdzeniu przesłania.",
        "Key saved. Starting the first backup and the automatic backup. I'll report the result once the upload is "
        "verified."),
    "backup.chat_save_key_again": (
        "Сохрани файл ключа отдельно от сервера и напиши мне, когда сохранишь. Повторно отправляю файл.",
        "Zapisz plik klucza osobno od serwera i napisz mi, kiedy go zapiszesz. Wysyłam plik ponownie.",
        "Save the key file separately from the server and tell me once it's saved. I'm sending the file again."),
    "backup.chat_starting": (
        "Запускаю копию и автоматический бекап. Сообщу результат после проверки загрузки.",
        "Uruchamiam kopię i automatyczny backup. Dam znać o wyniku po sprawdzeniu przesłania.",
        "Starting the backup and the automatic backup. I'll report the result once the upload is verified."),
    "backup.chat_repeating": (
        "Повторяю создание и проверку копии.", "Ponawiam tworzenie i sprawdzanie kopii.",
        "Repeating the backup and its check."),
    "backup.chat_enabled_last": (
        "Автобекап включён. Последняя успешная копия: {date}.{tail}",
        "Automatyczny backup jest włączony. Ostatnia udana kopia: {date}.{tail}",
        "The automatic backup is on. Last successful backup: {date}.{tail}"),
    "backup.chat_last_failed": (
        " Последняя попытка завершилась ошибкой; предыдущая копия сохранена.",
        " Ostatnia próba zakończyła się błędem; poprzednia kopia jest zachowana.",
        " The last attempt ended with an error; the previous backup is kept."),
    "backup.chat_enabled_unconfirmed": (
        "Автобекап включён, но успешная первая копия ещё не подтверждена. Попроси меня повторить копию, чтобы "
        "проверить ещё раз.",
        "Automatyczny backup jest włączony, ale pierwsza udana kopia nie została jeszcze potwierdzona. Poproś mnie o "
        "ponowienie kopii, żeby sprawdzić jeszcze raz.",
        "The automatic backup is on, but a successful first backup is not confirmed yet. Ask me to run it again to "
        "repeat the check."),
    "backup.chat_github_login": (
        "Подключим GitHub. Сейчас пришлю ссылку и одноразовый код для входа. Если аккаунта ещё нет, сначала "
        "зарегистрируйся на https://github.com/signup. Дальше я сам создам приватный репозиторий и настрою копии.",
        "Podłączymy GitHub. Zaraz wyślę link i jednorazowy kod do logowania. Jeśli nie masz jeszcze konta, najpierw "
        "zarejestruj się na https://github.com/signup. Dalej sam utworzę prywatne repozytorium i skonfiguruję kopie.",
        "Let's connect GitHub. I'll send a link and a one-time sign-in code now. If you don't have an account yet, sign "
        "up first at https://github.com/signup. Then I'll create a private repository and set up the backups myself."),
    "backup.chat_manual": (
        "Подключим автоматический бекап. Если ещё нет GitHub — зарегистрируйся: https://github.com/signup\n\nОткрой "
        "https://github.com/new, назови репозиторий my-agent-backup, выбери Private и добавь README. Создай его и "
        "пришли сюда ссылку. Дальше подскажу, как дать доступ только к этому репозиторию. Терминал не нужен. Если "
        "передумаешь — скажи мне.",
        "Podłączymy automatyczny backup. Jeśli nie masz jeszcze GitHub — zarejestruj się: "
        "https://github.com/signup\n\nOtwórz https://github.com/new, nazwij repozytorium my-agent-backup, wybierz "
        "Private i dodaj README. Utwórz je i wyślij tutaj link. Potem podpowiem, jak dać dostęp tylko do tego "
        "repozytorium. Terminal nie jest potrzebny. Jeśli się rozmyślisz — powiedz mi.",
        "Let's connect the automatic backup. If you don't have GitHub yet, sign up: "
        "https://github.com/signup\n\nOpen https://github.com/new, name the repository my-agent-backup, choose "
        "Private and add a README. Create it and send the link here. Then I'll show how to give access to this "
        "repository only. No terminal needed. If you change your mind, just tell me."),
    "backup.chat_token_guide": (
        "Теперь создай токен доступа: {url}\n\nRepository access → Only select repositories → выбери только {repo}.\n"
        "Permissions → Contents: Read and write. Другие права не нужны. Нажми Generate token, скопируй его и пришли сюда "
        "отдельным текстовым сообщением.\n\nОбработчик удалит это сообщение и сохранит токен отдельно от переписки и "
        "бекапа. Не присылай пароль GitHub. Токен будет действовать 90 дней; после окончания срока его нужно обновить.",
        "Teraz utwórz token dostępu: {url}\n\nRepository access → Only select repositories → wybierz tylko {repo}.\n"
        "Permissions → Contents: Read and write. Inne uprawnienia nie są potrzebne. Kliknij Generate token, skopiuj go "
        "i wyślij tutaj osobną wiadomością tekstową.\n\nObsługa usunie tę wiadomość i zapisze token osobno od rozmowy i "
        "backupu. Nie wysyłaj hasła do GitHub. Token będzie ważny 90 dni; po tym czasie trzeba go odnowić.",
        "Now create an access token: {url}\n\nRepository access → Only select repositories → choose only {repo}.\n"
        "Permissions → Contents: Read and write. No other permissions are needed. Click Generate token, copy it and send "
        "it here as a separate text message.\n\nThe handler will delete that message and keep the token apart from the "
        "chat and the backup. Don't send your GitHub password. The token is valid for 90 days; after that it has to be "
        "renewed."),
    "backup.chat_repository_needed": (
        "Нужна ссылка на приватный репозиторий GitHub с README, например https://github.com/логин/my-agent-backup.",
        "Potrzebny jest link do prywatnego repozytorium GitHub z README, na przykład "
        "https://github.com/login/my-agent-backup.",
        "I need the link to a private GitHub repository with a README, for example "
        "https://github.com/login/my-agent-backup."),
    "backup.chat_no_key_yet": (
        "Бекап ещё не подключён, поэтому ключа восстановления пока нет. Скажи, когда подключаем.",
        "Backup nie jest jeszcze podłączony, więc klucza odtwarzania jeszcze nie ma. Powiedz, kiedy podłączamy.",
        "The backup isn't connected yet, so there's no recovery key so far. Tell me when to connect it."),
    "backup.chat_device_code": (
        "Открой https://github.com/login/device и введи код {code}. Войди в свой GitHub и подтверди доступ GitHub CLI. "
        "Пароль или токен сюда присылать не нужно. После входа я сам создам приватный репозиторий.",
        "Otwórz https://github.com/login/device i wpisz kod {code}. Zaloguj się do swojego GitHub i potwierdź dostęp "
        "GitHub CLI. Hasła ani tokena nie trzeba tu wysyłać. Po zalogowaniu sam utworzę prywatne repozytorium.",
        "Open https://github.com/login/device and enter the code {code}. Sign in to your GitHub and confirm GitHub CLI "
        "access. No need to send a password or token here. After you sign in I'll create the private repository "
        "myself."),
    "backup.chat_github_ready": (
        "GitHub подключён. Приватный репозиторий: https://github.com/{repo}. Запускаю автоматический бекап.",
        "GitHub podłączony. Prywatne repozytorium: https://github.com/{repo}. Uruchamiam automatyczny backup.",
        "GitHub connected. Private repository: https://github.com/{repo}. Starting the automatic backup."),
    "backup.chat_github_key": (
        "GitHub подключён. Приватный репозиторий: https://github.com/{repo}. Сохрани файл ключа восстановления "
        "отдельно от сервера и напиши мне, когда сохранишь.",
        "GitHub podłączony. Prywatne repozytorium: https://github.com/{repo}. Zapisz plik klucza odtwarzania osobno "
        "od serwera i napisz mi, kiedy go zapiszesz.",
        "GitHub connected. Private repository: https://github.com/{repo}. Save the recovery key file separately from "
        "the server and tell me once it's saved."),
    # Product owner, 13.11.2026: tg-answer-check hands a reply back to the agent in the owner's language.
    "answer.source": (
        "Ответ не отправлен. Открой разрешённый первоисточник ({source}, строка {line}) в этом запросе. "
        "Сверь детали или убери утверждение и скажи, что не удалось проверить. Не повторяй действие.",
        "Odpowiedź wstrzymana. Wiersz {line} — otwórz dozwolone źródło ({source}) w tym żądaniu. "
        "Sprawdź szczegóły lub usuń stwierdzenie i wskaż, czego nie udało się potwierdzić. Nie powtarzaj czynności.",
        "Reply held. For line {line}, open the authorized original source ({source}) in this request. "
        "Check the details or remove the claim and state what you couldn't verify. Don't repeat the action."),
    "answer.source_seen": (
        "Ответ не отправлен. Полученный результат ({source}) не подтверждает утверждение (строка {line}). "
        "Уточни или убери его либо сверь с другим подходящим источником. Не повторяй то же действие.",
        "Odpowiedź wstrzymana. Wynik ({source}) nie potwierdza stwierdzenia w wierszu {line}. "
        "Popraw je, usuń lub sprawdź w innym odpowiednim źródle. Nie powtarzaj tej samej czynności.",
        "Reply held. The available result ({source}) does not support a claim on line {line}. "
        "Correct or remove it, or check another relevant source. Do not repeat the same action."),
    "answer.done": (
        "Проверка ответа, один раз на запрос. Ответ задержан. Нет подтверждения ({found}). "
        "Сначала проверь результат, чтобы не повторить действие. "
        "Для нового действия нужен результат этого запроса. Для сводки учитывай и предыдущие 10 минут. "
        "Запрос от: {who}. Проверь саму вещь (файл, "
        "задачу, страницу, архив чата) и напиши, что видишь; если это было раньше — напиши когда. Потом отправь ответ "
        "ещё раз.",
        "Kontrola odpowiedzi, raz na prośbę. Odpowiedź wstrzymana. Brak potwierdzenia ({found}). "
        "Najpierw sprawdź wynik, żeby nie powtórzyć czynności. Nowa czynność wymaga "
        "wyniku z tej tury. W podsumowaniu uwzględnij też poprzednie 10 minut. Prośba od: {who}. "
        "Sprawdź samą rzecz (plik, zadanie, stronę, archiwum czatu) i napisz, co widzisz; jeśli to było wcześniej, napisz "
        "kiedy. Potem wyślij odpowiedź ponownie.",
        "Answer check, once per request. Reply held. No confirmation for this claim ({found}). "
        "Check the outcome first to avoid repeating the action. A new action needs "
        "a result from this turn. For a summary, also consider the previous 10 minutes. Request from: {who}. Check "
        "the thing itself (the file, the task, the page, the chat archive) and say what you see; if it happened "
        "earlier, say when. Then send the reply again."),
    "answer.launch": (
        "Проверка ответа, один раз на запрос: ответ ещё не отправлен. Ты пишешь: «{sentence}». В этом ходе ты запустил "
        "{what}, но после запуска ничем не проверил, что оно работает. Запрос от: {who}. Посмотри процесс (ps, pgrep), "
        "первые строки его журнала или вывода, задачу в списке (reminder-task status) или файл, который оно должно дать, "
        "и напиши увиденный факт. Проверить нечем — так и напиши: «не проверял». Потом отправь ответ ещё раз.",
        "Kontrola odpowiedzi, raz na prośbę: odpowiedź nie została jeszcze wysłana. Piszesz: «{sentence}». W tej turze "
        "uruchomiłeś {what}, ale po uruchomieniu niczym nie sprawdziłeś, że to działa. Prośba od: {who}. Sprawdź proces "
        "(ps, pgrep), pierwsze wiersze jego dziennika lub wyjścia, zadanie na liście (reminder-task status) albo plik, "
        "który ma powstać, i napisz, co zobaczyłeś. Jeśli nie ma czym sprawdzić, napisz wprost: «nie sprawdzałem». Potem "
        "wyślij odpowiedź ponownie.",
        "Answer check, once per request: the reply has not been sent yet. It says: «{sentence}». In this turn you "
        "started {what}, but after the start nothing checked that it works. Request from: {who}. Look at the process "
        "(ps, pgrep), the first lines of its log or output, the task in the list (reminder-task status) or the file it "
        "should produce, and write the fact you saw. If there is nothing to check it with, say so: «not checked». Then "
        "send the reply again."),
    "answer.cant": (
        "Проверка ответа, один раз на запрос: ответ ещё не отправлен. Ты пишешь, что не можешь: «{sentence}». С момента "
        "запроса ты ничего не пробовал. Запрос от: {who}. Попробуй своими средствами: свои программы (~/bin), браузер, "
        "свои навыки. Потом напиши, что именно не вышло (что показал сайт или программа) и что нужно от человека. Если "
        "отказа требует правило или охранник — отправь ответ ещё раз как есть.",
        "Kontrola odpowiedzi, raz na prośbę: odpowiedź nie została jeszcze wysłana. Piszesz, że nie możesz: "
        "«{sentence}». Od prośby niczego nie próbowałeś. Prośba od: {who}. Spróbuj własnymi środkami: swoimi programami "
        "(~/bin), przeglądarką, swoimi umiejętnościami. Potem napisz, co dokładnie nie wyszło (co pokazała strona albo "
        "program) i czego potrzeba od człowieka. Jeśli odmowy wymaga reguła albo strażnik, wyślij odpowiedź ponownie bez "
        "zmian.",
        "Answer check, once per request: the reply has not been sent yet. It says you can't: «{sentence}». Since the "
        "request you have tried nothing. Request from: {who}. Try with your own means: your programs (~/bin), the "
        "browser, your skills. Then say what exactly did not work (what the site or the program showed) and what is "
        "needed from the person. If a rule or a guard requires the refusal, send the reply again as it is."),
    "answer.giveup": (
        "Проверка ответа, один раз на запрос. Ответ ещё не отправлен. Ты пишешь «{sentence}». Запрос от: {who}. "
        "Разберись в ошибке и проверь, что уже произошло. Не дублируй отправку или публикацию. "
        "Устрани причину или попробуй другой разрешённый способ. Проверь результат. Не обходи ограничения "
        "и не подключай другой сервис без разрешения. Если без человека дальше нельзя, укажи препятствие, "
        "что проверил и один нужный шаг. Обязательный отказ отправь без изменений.",
        "Kontrola odpowiedzi, raz na prośbę. Odpowiedź nie została jeszcze wysłana. Piszesz «{sentence}». "
        "Prośba od: {who}. Sprawdź błąd i ustal, co już się udało. Nie powtarzaj wysyłki ani publikacji. "
        "Usuń przyczynę albo użyj innej dozwolonej metody. Sprawdź wynik. Nie omijaj ograniczeń i nie zmieniaj "
        "usługi bez pozwolenia. Jeśli potrzebna jest pomoc człowieka, podaj przeszkodę, co sprawdziłeś i jeden "
        "potrzebny krok. Wymaganą odmowę wyślij bez zmian.",
        "Answer check, once per request. The reply has not been sent yet. It says «{sentence}». Request from: {who}. "
        "Inspect the error and check what already happened. Do not duplicate a send or publication. "
        "Fix the cause or try another authorized method. Verify the result. Respect access limits and do not "
        "switch services without permission. If only a person can proceed, state the blocker, what you checked "
        "and the one step needed. Send a mandatory refusal unchanged."),
    "answer.pushback": (
        "Проверка ответа, один раз на запрос: ответ ещё не отправлен. Ты возвращаешь работу человеку: «{sentence}» — и "
        "ничего не проверил и не дал точного шага. Запрос от: {who}. Отказ, которого требует правило, оставь как есть. А "
        "для того, что нужно человеку: посмотри, какие пути подключения у тебя есть (свой навык или программа "
        "подключения этого сервиса, состояние подключения), и либо подключи сам, либо дай один точный шаг — ссылку или "
        "команду, которую ты сейчас получил, и что будет после него. Потом отправь ответ ещё раз.",
        "Kontrola odpowiedzi, raz na prośbę: odpowiedź nie została jeszcze wysłana. Oddajesz pracę człowiekowi: "
        "«{sentence}» — niczego nie sprawdziłeś i nie podałeś dokładnego kroku. Prośba od: {who}. Odmowę, której wymaga "
        "reguła, zostaw bez zmian. A w tym, czego potrzebuje człowiek: sprawdź, jakie masz drogi podłączenia (swoją "
        "umiejętność albo program do podłączenia tej usługi, stan połączenia), i albo podłącz sam, albo podaj jeden "
        "dokładny krok — link albo polecenie, które właśnie otrzymałeś, i co będzie po nim. Potem wyślij odpowiedź "
        "ponownie.",
        "Answer check, once per request: the reply has not been sent yet. You hand the work back to the person: "
        "«{sentence}» — with nothing checked and no exact step. Request from: {who}. A refusal a rule requires stays as "
        "it is. For what the person needs: look at the ways to connect you have (your skill or program that connects "
        "this service, the connection's state), and either connect it yourself or give one exact step — the link or "
        "command you just got, and what happens after it. Then send the reply again."),
    # 24.12.2026: a forwarded post and the owner's voice note about it got one answer and then a second, empty line for
    # the voice. The reply that answers both names the newer message in `covers` and closes it.
    "answer.lock": (
        "Ответ ещё не отправлен: пока ты его готовил, этот же человек написал ещё (ниже целиком, по порядку). Он ждёт "
        "один ответ на всё, что прислал подряд. Если новое относится к тому же (комментарий к пересланному или фото, "
        "продолжение мысли, уточнение), учти его сейчас: начни нужную работу в этом ходе, дай один ответ на всё и "
        "передай в reply параметр covers с записями этих сообщений из последней строки, без изменений. Больше они не "
        "придут. Всё остальное придёт отдельным запросом сразу после этого хода: другое дело, действие, которому нужен "
        "собственный запрос человека (отправить от его имени, доступ, постоянное правило), и то, чего нет в последней "
        "строке. Там на него ответишь, там и начнёшь работу.",
        "Odpowiedź nie została jeszcze wysłana: kiedy ją przygotowywałeś, ta sama osoba napisała coś jeszcze (poniżej w "
        "całości, po kolei). Ta osoba czeka na jedną odpowiedź na wszystko, co wysłała pod rząd. Jeśli nowe dotyczy tego "
        "samego (komentarz do przekazanej wiadomości lub zdjęcia, dalszy ciąg myśli, doprecyzowanie), uwzględnij je "
        "teraz: zacznij potrzebną pracę w tej turze, daj jedną odpowiedź na wszystko i podaj w reply parametr covers z "
        "wpisami tych wiadomości z ostatniego wiersza, bez zmian. Więcej nie przyjdą. Cała reszta przyjdzie jako osobna "
        "prośba zaraz po tej turze: inna sprawa, działanie, które wymaga własnej prośby tej osoby (wysłać w jej imieniu, "
        "dostęp, stała reguła), i to, czego nie ma w ostatnim wierszu. Tam na to odpowiesz i tam zaczniesz pracę.",
        "The reply has not been sent yet: while you were preparing it, the same person wrote more (below, whole, in "
        "order). That person expects one answer to everything sent in a row. If the new messages belong to the same "
        "matter (a comment on a forwarded post or a photo, the rest of a thought, a correction), take them in now: start "
        "the work they need in this turn, answer everything in one reply and pass covers in it with the entries of these "
        "messages from the last line, unchanged. They will not come again. Everything else comes to you as a request of "
        "its own right after this turn: another matter, an action that needs the person's own request (sending as them, "
        "access, a lasting rule), and anything missing from the last line. Answer it there and start its work there."),
    "answer.who.owner": ("владелец", "właściciel", "the owner"),
    "answer.who.other": ("другой человек в этом чате, не владелец", "inna osoba w tym czacie, nie właściciel",
                         "another person in this chat, not the owner"),
    "answer.who.unknown": ("не определено", "nie ustalono", "not determined"),
    # Nooman, 13.11.2026: the agent's Claude settings could not be read, and it may run on a key: no link goes out.
    "relogin.settings_unreadable": (
        "Не удалось прочитать настройки Claude на сервере, поэтому ссылку для входа не отправляю. Напиши нам — это "
        "нужно посмотреть.",
        "Nie udało się odczytać ustawień Claude na serwerze, więc nie wysyłam linku do logowania. Napisz do nas — "
        "trzeba to sprawdzić.",
        "I could not read the Claude settings on the server, so I'm not sending a sign-in link. Write to us — this "
        "needs a look."),
}
for _key, (_ru, _pl, _en) in _LATER_NOTICES.items():
    RUSSIAN_NOTICES[_key], POLISH_NOTICES[_key], ENGLISH_NOTICES[_key] = _ru, _pl, _en
LOCALE_NOTICES = {"ru": RUSSIAN_NOTICES, "pl": POLISH_NOTICES, "en": ENGLISH_NOTICES}

# Owner, 13.11.2026 (Nooman): an agent whose Claude Code reaches the model with a key from apiKeyHelper has no
# Claude account to sign in to, top up or verify, and Anthropic allows no claude.ai login inside another company's
# product. Its notices never send the owner to claude.ai, a subscription or /relogin. Each entry is (uk, ru, pl, en):
# the Ukrainian at the call sites is the subscription copy, so the key copy keeps its own.
_KEY_REFUSED = (
    "Модель не приймає мій ключ доступу. Напиши нам — треба перевірити або замінити ключ.",
    "Модель не принимает мой ключ доступа. Напиши нам — нужно проверить или заменить ключ.",
    "Model nie przyjmuje mojego klucza dostępu. Napisz do nas — trzeba sprawdzić albo wymienić klucz.",
    "The model does not accept my access key. Write to us — the key needs to be checked or replaced.")
_KEY_CLOSED = (
    "Доступ до моделі за моїм ключем закрито. Напиши нам — це треба подивитися.",
    "Доступ к модели по моему ключу закрыт. Напиши нам — это нужно посмотреть.",
    "Dostęp do modelu na moim kluczu jest zamknięty. Napisz do nas — trzeba to sprawdzić.",
    "Model access on my key is closed. Write to us — this needs a look.")
_KEY_CREDITS = (
    "Закінчились кредити на роботу моделі або досягнуто місячного ліміту витрат. Поповни баланс або напиши нам — "
    "щойно кредити з'являться, я запрацюю сам.",
    "Закончились кредиты на работу модели или достигнут месячный лимит расходов. Пополни баланс или напиши нам — "
    "как только кредиты появятся, я заработаю сам.",
    "Skończyły się kredyty na pracę modelu albo osiągnięto miesięczny limit wydatków. Doładuj saldo albo napisz do "
    "nas — gdy tylko pojawią się kredyty, zacznę działać sam.",
    "The credits for the model have run out, or the monthly spending limit is reached. Top up the balance or write "
    "to us — as soon as there are credits, I'll start working by myself.")
API_KEY_NOTICES = {
    "health.subscription": _KEY_CLOSED,
    "health.on_hold": _KEY_CLOSED,
    "health.verification": _KEY_CLOSED,
    "health.billing": _KEY_CREDITS,
    "health.logged_out": _KEY_REFUSED,
    "health.relogin_needed": _KEY_REFUSED,
    "health.limit": (
        "Уперся в ліміт частоти запитів до моделі. Він знімається сам за кілька хвилин; якщо триває довше — напиши нам.",
        "Упёрся в лимит частоты запросов к модели. Он снимается сам за несколько минут; если дольше — напиши нам.",
        "Trafiłem na limit częstotliwości zapytań do modelu. Znika sam po kilku minutach; jeśli trwa dłużej — napisz "
        "do nas.",
        "I've hit the model's request rate limit. It lifts by itself within a few minutes; if it lasts longer, write "
        "to us."),
    "queue.login_refused": (
        "⚠️ Модель не приймає мій ключ доступу, тому запити зараз не виконуються. Усі вони збережені: щойно доступ "
        "відновиться, виконаю їх по черзі — надсилати повторно не потрібно. Напиши нам — треба перевірити ключ.",
        "⚠️ Модель не принимает мой ключ доступа, поэтому запросы сейчас не выполняются. Все они сохранены: как только "
        "доступ восстановится, выполню их по очереди — отправлять повторно не нужно. Напиши нам — нужно проверить ключ.",
        "⚠️ Model nie przyjmuje mojego klucza dostępu, więc prośby nie są teraz wykonywane. Wszystkie są zapisane: gdy "
        "tylko dostęp wróci, wykonam je po kolei — nie trzeba wysyłać ich ponownie. Napisz do nas — trzeba sprawdzić "
        "klucz.",
        "⚠️ The model does not accept my access key, so requests are not being carried out right now. They are all "
        "saved: once access is back I'll carry them out in order — no need to resend them. Write to us — the key needs "
        "checking."),
    "queue.account_unavailable": tuple("⚠️ " + text for text in _KEY_CLOSED),
    "queue.subscription_expired": tuple("⚠️ " + text for text in _KEY_CLOSED),
    "queue.subscription_required": tuple("⚠️ " + text for text in _KEY_CLOSED),
    "queue.billing": tuple("⚠️ " + text for text in _KEY_CREDITS),
    "relogin.api_key": (
        "Я працюю за ключем доступу. Вхід у Claude не потрібен, посилання не буде. Якщо є збій, опиши його мені.",
        "Я работаю по ключу доступа. Вход в Claude не нужен, ссылки не будет. Если есть сбой, опиши его мне.",
        "Korzystam z klucza dostępu. Logowanie do Claude nie jest potrzebne, więc nie będzie linku. Jeśli coś nie działa, opisz mi problem.",
        "I use an access key. There’s no need to sign in to Claude, so there’s no sign-in link. If something isn’t working, tell me what happened."),
}


def api_key_access(home: Path) -> bool | None:
    """True: Claude Code here reaches the model with a key from apiKeyHelper (a Nooman agent). False: a Claude login
    (no settings, or settings without a helper). None: the settings exist but cannot be read, so nothing that sends a
    login link may go ahead. The file is the one Claude Code reads (CLAUDE_CONFIG_DIR, else ~/.claude)."""
    settings = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude") / "settings.json"
    try:
        settings.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return None
    # The entry exists: from here every failure, a dangling link included, is "cannot be read", never a login.
    try:
        # One open, bounded read; a FIFO in its place neither blocks nor counts.
        with open(os.open(settings, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)), "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                return None
            data = handle.read(1_048_577)
    except OSError:
        return None
    try:
        parsed = json.loads(data.decode("utf-8")) if len(data) <= 1_048_576 else None
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    helper = parsed.get("apiKeyHelper")
    return isinstance(helper, str) and bool(helper.strip())


def owner_notice_locale(home: Path) -> str:
    profile = home / ".agent-profile.env"
    try:
        metadata = profile.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 or metadata.st_size > 65536:
            return "uk"
        lines = profile.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return "uk"
    found = []
    for line in lines:
        key, separator, raw = line.partition("=")
        if separator and key == "OWNER_NOTICE_LOCALE":
            try:
                values = shlex.split(raw, posix=True)
            except ValueError:
                return "uk"
            if len(values) != 1:
                return "uk"
            found.extend(values)
    return found[0] if len(found) == 1 and found[0] in {"uk", "ru", "pl", "en"} else "uk"


MONTHS = {
    "uk": ("січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня",
           "жовтня", "листопада", "грудня"),
    "ru": ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
           "октября", "ноября", "декабря"),
    "pl": ("stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września",
           "października", "listopada", "grudnia"),
    "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December"),
}


def named_time_zone(home: Path) -> str | None:
    """TIMEZONE from the agent's live profile when it names a real zone, else None."""
    try:
        lines = (home / ".agent-profile.env").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return None
    found = [line.partition("=")[2].strip().strip("'\"") for line in lines if line.startswith("TIMEZONE=")]
    if len(found) != 1:
        return None
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(found[0])
    except (ValueError, KeyError, OSError):
        return None
    return found[0]


def agent_time_zone(home: Path) -> str:
    """TIMEZONE from the agent's live profile, or UTC."""
    return named_time_zone(home) or "UTC"


# Owner, 03.10.2026 (one agent): the person hears that it is the plan's limit and when it resets.
LIMIT_REACHED = {  # (no reset known, with the reset time)
    "uk": ("Уперся в ліміт Claude за тарифом — відповім, щойно він скинеться",
           "Уперся в ліміт Claude за тарифом — відповім після"),
    "ru": ("Упёрся в лимит Claude по тарифу — отвечу, как только он сбросится",
           "Упёрся в лимит Claude по тарифу — отвечу после"),
    "pl": ("Wyczerpał się limit Claude w planie — odpowiem, gdy tylko się odnowi",
           "Wyczerpał się limit Claude w planie — odpowiem po"),
    "en": ("I've hit my Claude plan limit — I'll reply as soon as it resets",
           "I've hit my Claude plan limit — I'll reply after"),
}


def accepted_line(home: Path, reset_epoch_ms: int | None, now_ms: int) -> str:
    """The limit line, the same as the receiver's and the corporate runtime's.

    The reset in the agent's zone, its date only when that is not today there,
    and the zone named only when the profile sets none.
    """
    locale = owner_notice_locale(home)
    later, after = (feminine_words(text, LIMIT_FEMININE_SWAPS.get(locale, ()), home) for text in LIMIT_REACHED[locale])
    if not reset_epoch_ms:
        return later
    return f"{after} {reset_time_text(home, reset_epoch_ms, now_ms, locale)}"


def reset_time_text(home: Path, reset_epoch_ms: int, now_ms: int, locale: str) -> str:
    """The reset in the agent's zone: its time, the date only when that is not today there, the zone only when the
    profile names none. The scheduler's task notice words its limit with it too (one agent, 05.10.2026)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    named = named_time_zone(home)
    zone = named or "UTC"
    at = datetime.fromtimestamp(reset_epoch_ms / 1000, ZoneInfo(zone))
    today = datetime.fromtimestamp(now_ms / 1000, ZoneInfo(zone)).date()
    day = "" if at.date() == today else f" {at.day} {MONTHS[locale][at.month - 1]}"
    return f"{at:%H:%M}{day}" + ("" if named else f" ({zone})")


def agent_feminine(home: Path) -> bool:
    """AGENT_GENDER=female in the agent's live profile (install-core keeps only male or female there)."""
    profile = home / ".agent-profile.env"
    try:
        metadata = profile.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 or metadata.st_size > 65536:
            return False
        lines = profile.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return False
    # The receiver and the company module read it the same way: one line, female, quoted or not.
    found = [line.strip() for line in lines if line.startswith("AGENT_GENDER=")]
    return len(found) == 1 and re.fullmatch(r"""AGENT_GENDER=(['"]?)female\1""", found[0]) is not None


# Owner, 01.12.2026 («по роду агента»): an agent with AGENT_GENDER=female speaks of herself in the feminine. Each notice
# that speaks of the agent in a gendered form lists its own swaps per language, so a word about someone else in the same
# text («Він сам відпустить» of the limit, «Глянь сам» to the owner) stays as it is; the Ukrainian copy at each call site
# stays the only one. (One agent rewrote a masculine word in her plugin cache, and its byte check stopped her restarts.)
FEMININE_SWAPS: dict[str, dict[str, tuple[tuple[str, str], ...]]] = {
    "queue.accepted": {"uk": (("Прийняв", "Прийняла"),), "ru": (("Принял", "Приняла"),),
                       "pl": (("Przyjąłem", "Przyjęłam"),)},
    "queue.hung_stopped": {"uk": (("зупинив", "зупинила"),), "ru": (("остановил", "остановила"),),
                           "pl": (("zatrzymałem", "zatrzymałam"),)},
    "queue.restarted": {"uk": (("продовжу його сам", "продовжу його сама"),)},
    "health.limit": {"uk": (("Уперся", "Уперлася"),), "ru": (("Упёрся", "Упёрлась"),),
                     "pl": (("Wyczerpałem", "Wyczerpałam"), ("Trafiłem", "Trafiłam"))},
    "health.crash_stopped": {"uk": (("зупинився", "зупинилася"),), "ru": (("остановился", "остановилась"),),
                             "pl": (("zatrzymałem", "zatrzymałam"),)},
    "health.crash_running": {"uk": (("не зміг сам", "не змогла сама"),), "ru": (("не смог сам", "не смогла сама"),),
                             "pl": (("samemu", "samej"),)},
    "health.malformed_tool": {"uk": (("не зміг сам", "не змогла сама"),), "ru": (("не смог сам", "не смогла сама"),),
                              "pl": (("samemu", "samej"),)},
    "health.answered_unsettled": {"uk": (("відповів", "відповіла"),), "ru": (("ответил", "ответила"),),
                                  "pl": (("Odpowiedziałem", "Odpowiedziałam"),)},
    "health.corporate_unavailable": {"uk": (("відповів", "відповіла"),), "ru": (("ответил", "ответила"),),
                                     "pl": (("odpowiedziałem", "odpowiedziałam"),)},
    "health.logged_out": {"pl": (("Zostałem wylogowany", "Zostałam wylogowana"),)},
    "health.relogin_needed": {"pl": (("Zostałem wylogowany", "Zostałam wylogowana"),)},
    "health.subscription": {"uk": (("запрацюю сам", "запрацюю сама"),), "ru": (("заработаю сам", "заработаю сама"),),
                            "pl": (("zacznę działać sam", "zacznę działać sama"),)},
    "health.billing": {"uk": (("запрацюю сам", "запрацюю сама"),), "ru": (("заработаю сам", "заработаю сама"),),
                       "pl": (("zacznę działać sam", "zacznę działać sama"),)},
    "queue.billing": {"uk": (("запрацюю сам", "запрацюю сама"),), "ru": (("заработаю сам", "заработаю сама"),),
                      "pl": (("zacznę działać sam", "zacznę działać sama"),)},
    "health.anthropic_down": {"uk": (("повернусь сам", "повернусь сама"),), "ru": (("вернусь сам", "вернусь сама"),),
                              "pl": (("Wrócę sam", "Wrócę sama"),)},
    "unstick.restart_failed": {"uk": (("не зміг", "не змогла"),), "ru": (("не смог", "не смогла"),)},
    "auth.queued": {"ru": (("перезапустил", "перезапустила"),)},
    "backup.chat_github_login": {"uk": (("я сам створю", "я сама створю"),), "ru": (("я сам создам", "я сама создам"),),
                                 "pl": (("sam utworzę", "sama utworzę"),)},
    "backup.chat_device_code": {"uk": (("я сам створю", "я сама створю"),), "ru": (("я сам создам", "я сама создам"),),
                                "pl": (("sam utworzę", "sama utworzę"),)},
    "secretary.new_lead": {"uk": (("Відповідаю сам", "Відповідаю сама"),), "ru": (("Отвечаю сам", "Отвечаю сама"),),
                           "pl": (("Odpowiadam sam", "Odpowiadam sama"),)},
    "secretary.what_dialog": {"uk": (("я сам відповідаю", "я сама відповідаю"),)},
    "secretary.gave_up": {"uk": (("не відповідав", "не відповідала"),)},
}
# The limit line of accepted_line (LIMIT_REACHED); Polish and English say it without a gender.
LIMIT_FEMININE_SWAPS = {"uk": (("Уперся", "Уперлася"),), "ru": (("Упёрся", "Упёрлась"),)}


def feminine_words(text: str, swaps: tuple[tuple[str, str], ...], home: Path) -> str:
    """The text with these masculine words of the agent in the feminine when the profile says female; else as it is."""
    if not swaps or not agent_feminine(home):
        return text
    for masculine, feminine in swaps:
        text = re.sub(rf"(?<!\w){re.escape(masculine)}(?!\w)", feminine, text)
    return text


def notice_text(key: str, ukrainian: str, *, home: Path) -> str:
    locale = owner_notice_locale(home)
    words = locale  # the language the returned text is in: Ukrainian when a locale has no copy of the key
    if key in API_KEY_NOTICES and api_key_access(home):
        text = API_KEY_NOTICES[key][("uk", "ru", "pl", "en").index(locale)]
    else:
        table = LOCALE_NOTICES.get(locale, {})
        text, words = (table[key], locale) if key in table else (ukrainian, "uk")
    return feminine_words(text, FEMININE_SWAPS.get(key, {}).get(words, ()), home)


# Owner, 08.12.2026: «если уже и не может сам, и там только это может сделать разработчик, то тогда он должен
# отправлять типа просто уведомление разработчику». A notice whose last sentence asks the owner to write to us is one
# only the developer can act on: the agent tells the developer itself (notify-developer) and the owner hears that it
# has. A notice the developer could not be told keeps its words, so the owner still learns that someone has to act.
_WRITE_US = re.compile(r"(?<!\w)(Напиши нам|Napisz do nas|Write to us)(?: — (\S)|\.)")
# A «quoted» part is the alert's data (a note's title, a connector's name): it never decides, and the developer does
# not see it (Codex, 08.12.2026: a vault alert named the owner's notes).
_QUOTED = re.compile(r"«[^»]*»")


def _told_words(phrase: str, text: str, home: Path | None) -> str:
    if phrase == "Napisz do nas":
        return "Programista został już powiadomiony"
    if phrase == "Write to us":
        return "The developer has already been told"
    # «Напиши нам» is the same in Ukrainian and Russian: the owner's notice language decides, and a Russian owner's
    # notice that fell back to Ukrainian (no copy of its key) shows it by its own letters.
    russian = owner_notice_locale(home) == "ru" if home is not None else True
    return ("Разработчику уже сообщено" if russian and not re.search(r"[іїєґІЇЄҐ]", text)
            else "Розробника вже повідомлено")


def developer_told(text: str, home: Path | None = None) -> tuple[str, str] | None:
    """(what the owner hears once the developer is told, what the developer is told), or None for a notice that asks
    nobody to write to us."""
    match = _WRITE_US.search(_QUOTED.sub(lambda quoted: "«" + "_" * (len(quoted[0]) - 2) + "»", text))
    if match is None:
        return None
    told = _told_words(match[1], text, home)
    after = text[match.start(2)] if match[2] else ""
    owner = text[:match.start()] + (f"{told} — {after}" if after else f"{told}.") + text[match.end():]
    developer = text[:match.start()] + after.upper() + text[match.end():]
    import html  # a health alert is sent as HTML; the developer's notice goes as plain text
    return owner, " ".join(_QUOTED.sub("«…»", html.unescape(developer)).split())


def tell_developer(text: str, key: str, *, home: Path) -> str:
    """The notice the owner hears: «the developer has already been told» once notify-developer told him now or earlier
    (the same key in six hours), the notice unchanged when he could not be told or the notice asks nobody to write."""
    told = developer_told(text, home)
    if told is None:
        return text
    import subprocess
    try:
        # The caller already routes the owner notice, including the owner's technical-alert preference.
        done = subprocess.run([str(home / "bin" / "notify-developer"), "--key", key, told[1]],
                              env={**os.environ, "AGENT_NOTICE_OWNER_ROUTED": "1"},
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=45)
    except (OSError, subprocess.SubprocessError):
        return text
    return told[0] if done.returncode == 0 else text


if __name__ == "__main__":
    # For a caller in another language (telegram-backup-chat.ts): `agent_notice_locale.py HOME KEY UKRAINIAN`
    # prints the copy in that agent's notice language, the Ukrainian one when it has none.
    import sys
    if len(sys.argv) == 4:
        print(notice_text(sys.argv[2], sys.argv[3], home=Path(sys.argv[1])), end="")
