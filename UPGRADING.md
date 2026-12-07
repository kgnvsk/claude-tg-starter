# Оновлення Novsky Starter

Єдине підтримуване джерело оновлень — `https://github.com/kgnvsk/claude-tg-starter.git`.

Ми публікуємо новий комплект у GitHub і в архіві. Публікація не запускає
оновлення встановлених агентів. Власник за бажанням передає архів Claude Code
з root-доступом до сервера агента (або адміністратору сервера) і просить
оновити агента зі збереженням памʼяті, налаштувань та доступів. Той перевіряє
випуск і застосовує його за цією інструкцією; сам агент зі свого
Telegram-чату себе не оновлює.

Цей архів оновлює агента на **Claude Code**. Варіант для Codex — окреме
завантаження з власною інструкцією; не запускай Claude `update.sh` для Codex.
Конфлікт із власними змінами не дозволяє їх стерти. Оновлення Novsky має
окремий канал і не є командою оновити всіх агентів.

Повний установщик потребує прав адміністратора сервера. Telegram-агент без
цих прав нічого не застосовує: він може пояснити власникові зміни випуску, а
оновлення виконує Claude Code з root-доступом або адміністратор. Отримання
кита саме по собі не надає додаткових прав і не означає, що оновлення вже
застосовано.

## Коротко для Claude: як оновити цього агента

Це порядок дій для Claude, якому власник передав цей архів. Детальні кроки нижче обов'язкові; тут їхня послідовність і чотири речі, які легко пропустити: резервний контекст і базу навичок старих установок, версії CLI, модель і квитанції.

**Хто оновлює.** Потрібен root на сервері агента: окрема сесія Claude Code з SSH-доступом root або адміністратор сервера. Агент не оновлює сам себе зі свого Telegram-чату: оновлення зупиняє його службу, а разом із нею й ту сесію, яка його веде, а звичайний агент root і не має. Якщо ти — цей агент, нічого не змінюй: скажи власникові, що оновлення запускає Claude Code з доступом до сервера, і передай йому цей архів.

**Своє не чіпати.** Зміни власника зберігаються завжди: файли агента, скіли, особистість, cron, модулі, налаштування й доступи. План керованих файлів (крок 1a) порівнює три версії. Якщо власник і новий комплект змінили той самий файл, план зупиняється зі статусом `blocked`: покажи власникові конфлікт і зливайте разом. Не перезаписуй його файли, не роби копій `.my`, не переписуй контрольну базу вручну.

**Ключ, а не токен.** Токен Telegram-бота в людини не питай: він уже на сервері. Novsky Starter ключа не потребує; далі — про платний комплект. Дала людина ключ — перевірку ліцензії (пункт 4) і `update.sh` (пункт 6) запускай лише з ним, без спроби без ключа. Багаторазовий Premium-ключ розробника магазин перевіряє сам: з ним із сервера йде лише ключ, без токена. Без ключа перевірка показує магазину токен бота, щоб той упізнав уже активованого бота. Агента, встановленого ще до ключів активації, магазин не знає, і без ключа перевірка відмовить — тоді попроси тільки ключ. Команди з ключем — у кроках 4 і 5 нижче.

**Порядок.** Спершу все перевір, нічого не змінюючи. Змінювати щось можна лише у вікні обслуговування кроку 4: там уже стоять пауза, блокування перезапуску, вимкнені керовані завдання й перевірена точна копія для відкату. Винятки — резервний контекст і база навичок старих установок (пункт 3), а з нею й база субагентів: їх готують до вікна, бо у вікні перевірка вже зупинила б оновлення.

1. Архів: розпакуй його поза живим шляхом, перевір (крок 1) і визнач шлях до нього як `STAGED_KIT`. На живу установку архів ніколи не копіюється поверх. Тека — у власності root, без запису для інших і доступна агентові на читання (наприклад, `install -d -m 755 /opt/novsky-kit-staging`), не `/tmp`: перевірки читають кит лише з такої теки й інакше відповідають `backup-context-unsafe-kit-location`.
2. Перевірки без змін — служба працює, нічого не змінено. Будь-яка зупинка тут означає, що агента не торкалися: скажи власникові причину.
   - Заморозка. Якщо існує `/etc/claude-tg-starter/updates-frozen` (будь-якого типу) — стоп: власник заборонив зміни на цьому сервері, і це стосується CLI та моделі так само, як комплекту. Передай власникові причину з цього файла.
   - Жива установка (крок 2): продукт, користувач `claude`, HOME `/home/claude`, одна служба `claude-telegram.service` і один poller. Другий instance (`claude-telegram@…`), окремі каталоги конфігурації чи стану, інший користувач або символьні посилання — стоп: цей порядок лише для канонічного основного агента.
   - CLI: `bash "$STAGED_KIT/assets/bin/update-agent-clis" --check` від root. Перевірка нічого не змінює. Невдача означає зламаний CLI — стоп: його лагодять окремо, до оновлення.
   - План керованих файлів (крок 1a). `blocked`, відсутня контрольна база або чужий продукт — стоп до злиття.
   - Корпоративний preflight (крок 2a), якщо модуль є.
   - Версії CLI і модель — лише прочитай і запиши:

     ```bash
     runuser -u claude -- "$STAGED_KIT/assets/lib/install-env" /home/claude npm ls -g --prefix /home/claude/.local --depth 0
     runuser -u claude -- "$STAGED_KIT/assets/lib/install-env" /home/claude npm ls -g --prefix /home/claude/.npm-global --depth 0
     python3 -c "import json;print(json.load(open('/home/claude/.claude/settings.json')).get('model'))"
     ```

     З цим випуском перевірені Claude Code `2.1.288` (не нижче `2.1.280`), Codex CLI `0.156.0` (лише якщо Codex встановлено) і модель Opus 5.5 — `"claude-opus-5-5[1m]"`. Новішу версію CLI не відкочуй: якщо агент на ній відповідає, лиши її. Якщо власник свідомо обрав іншу модель (наприклад, легшу через ліміти тарифу), спитай його зараз, до вікна.
3. Резервний контекст, потім резервні копії.
   - Резервний контекст — системна частина резервних копій: `/etc/novsky/backup-context`, `/usr/local/lib/novsky-backup` і `/etc/cron.d/novsky-*`. Він з'явився в комплекті 12 вересня 2026 року і не входить у відкат оновлення, тому `update.sh` у вікні його не змінює. Агентові, встановленому раніше, або зі старим зразком контексту `update.sh` у вікні відмовить (`backup context needs a reviewed migration`) і оновлення відкотиться. Переносить контекст установник нового комплекту — тут, до вікна, поки служба працює. Актуальний контекст блок не змінює. Перенесення службу не зупиняє, попередні файли зберігає в `/var/backups/novsky-backup-context/` і потребує доступу до GitHub: звідти один раз завантажується `age` із перевіреним хешем.

     ```bash
     ctx() { python3 -B "$STAGED_KIT/assets/lib/install-backup-context.py" "$@" --home /home/claude --user claude --unit claude-telegram.service --engine claude; }
     hold=/etc/systemd/system/claude-telegram.service.d
     if ctx --check-current; then echo "Резервний контекст актуальний"
     elif [ -e "$hold/zz-maintenance-hold.conf" ] || [ -e "$hold/zy-novsky-transaction.conf" ]; then echo "Лишилося блокування від попереднього оновлення — стоп"; false
     elif ctx --kit-origin-only && ctx --check-current; then echo "Резервний контекст перенесено"
     else echo "Резервний контекст не перенісся — стоп"; false; fi
     ```

     Переносяться лише відсутні файли й точні файли якогось релізу кита. «Стоп» завершує блок помилкою і означає, що службу й комплект не змінювали.
     - Блокування від попереднього оновлення: покажи власникові ці файли й нічого не прибирай сам.
     - `backup-context-local-changes`: у резервному контексті є файл, якого не писав жоден реліз кита, тобто правка власника (шлях — у `"detail"`). Нічого не змінено. Покажи файл власникові, і зливайте вручну.
     - `backup-context-configured-backup`: власник налаштував резервну копію ще на старому киті. Вона йде за старим розкладом, а планувальник, що його замінює, приходить лише з цим оновленням. Нічого не змінено, копія працює як працювала. Скажи власникові, що цей сервер оновлюємо разом із розробником комплекту.
     - `backup-context-refused`: перевірку запущено не від root або з чужим акаунтом чи службою (причина — у `"detail"`). Нічого не перевірено й не змінено; повтори від root із точними `--user` і `--unit`.
     - Інша невдача: передай власникові рядки `"error"` і `"detail"` з виводу.
   - База навичок старих установок. Агент, встановлений до появи `managed-skills-baseline.json`, не має контрольних сум навичок. Тому кожна навичка, яку кит відтоді змінив, для `install-core` виглядає правкою власника, і оновлення зупиниться вже у вікні. Засій базу тут, до вікна, з точного старого кита `TRUSTED_OLD_KIT` (крок 1a). Навичка, байти якої дорівнюють рендеру старого кита, — китова й оновиться. Навичку, змінену поза китом, без рішення власника не засіває ніхто.

     ```bash
     base=/home/claude/.claude/product/managed-skills-baseline.json
     skills() ( set -a; . /etc/claude-tg-starter/agent.env; set +a
       exec env -i PATH="$PATH" AGENT_NAME="$AGENT_NAME" OWNER_NAME="$OWNER_NAME" OWNER_TG_USERNAME="$OWNER_TG_USERNAME" OWNER_CHAT_ID="$OWNER_CHAT_ID" BOT_USERNAME="$BOT_USERNAME" TIMEZONE="$TIMEZONE" CALENDAR_EMAIL="$CALENDAR_EMAIL" AGENT_HOME=/home/claude AGENT_SERVICE=claude-telegram.service AGENT_USER=claude \
         python3 -B "$STAGED_KIT/assets/lib/reconcile-managed-skills.py" "$@" )
     check() { skills /home/claude/.claude/skills "$STAGED_KIT/assets/product/managed-skills.json" /home/claude/.claude/product/managed-skills.json --source "$STAGED_KIT/assets/skills" --external-source "$STAGED_KIT/assets/external-skills" --baseline "$base" --check >/dev/null; }
     if check; then echo "Конфліктів навичок немає"
     elif ! skills seed /home/claude/.claude/skills "$STAGED_KIT/assets/product/managed-skills.json" "$base" --old-source "$TRUSTED_OLD_KIT/assets/skills" --old-external "$TRUSTED_OLD_KIT/assets/external-skills" --source "$STAGED_KIT/assets/skills" --external-source "$STAGED_KIT/assets/external-skills" --keep-live "${KEEP_LIVE:-}" --take-kit "${TAKE_KIT:-}"; then
       echo "Навички, змінені поза китом, чекають рішення власника — стоп"; false
     elif check; then echo "Конфліктів навичок немає"
     else echo "Конфлікти навичок лишилися — стоп"; false; fi
     ```

     Засів запускається, лише коли перевірка знайшла конфлікти. Він пише базу лише за повного успіху, і наявні записи бази не змінює — тільки доповнює відсутні; вимкнені навички читає там, де вони лежать (`skills.disabled`). `"unresolved"` у його виводі — навички, змінені поза китом. Покажи їх власникові, і для кожної нехай він обере:
     - залишити живу копію (`KEEP_LIVE="a,b"`). Так буває, коли навичку оновлює власний апдейтер інструмента, як-от hyperframes;
     - взяти версію кита (`TAKE_KIT="c"`).

     Потім повтори блок. Остання перевірка має сказати «Конфліктів навичок немає»; інакше `install-core` у вікні зупиниться.
   - База субагентів старих установок. Агент, встановлений до Premium Kit `2026-09-06.fcc6bcef3b04`, не має `managed-agents-baseline.json`. Тому кожен субагент, якого кит відтоді змінив (у старих архівах це `README.md`, `researcher.md`, `worker.md`), для `install-core` теж виглядає правкою власника, і оновлення зупиниться у вікні (`конфлікт навичок або субагентів`). Засій і цю базу тут, до вікна, з того самого `TRUSTED_OLD_KIT`. Засіваються базові субагенти й активні ролі: `ACTIVE_ROLES` блок читає зі збереженої конфігурації, звідки їх бере й `install-core`. Перевіряє й засіває блок від імені агента: базу пише сам агент, як і у вікні.

     ```bash
     agents_base=/home/claude/.claude/product/managed-agents-baseline.json
     agents() { runuser -u claude -- env -i PATH="$PATH" HOME=/home/claude python3 -B "$STAGED_KIT/assets/lib/reconcile-managed-skills.py" "$@"; }
     if ! roles=$(python3 -B "$STAGED_KIT/assets/bin/saved-env-export" --value /etc/claude-tg-starter/agent.env ACTIVE_ROLES); then
       echo "Ролі агента не прочитано — стоп"; false
     elif agents agents /home/claude/.claude/agents "$STAGED_KIT/assets/agents" "$agents_base" --active-roles "$roles" --check >/dev/null; then
       echo "Конфліктів субагентів немає"
     elif agents seed-agents /home/claude/.claude/agents "$agents_base" --active-roles "$roles" --old-source "$TRUSTED_OLD_KIT/assets/agents" --source "$STAGED_KIT/assets/agents" --keep-live "${KEEP_LIVE_AGENTS:-}" --take-kit "${TAKE_KIT_AGENTS:-}"; then
       echo "Базу субагентів засіяно, конфліктів немає"
     elif [ $? = 1 ]; then echo "Субагенти, змінені поза китом, чекають рішення власника — стоп"; false
     else echo "Засів субагентів не вдався — стоп"; false; fi
     ```

     Засів запускається, лише коли перевірка знайшла конфлікти, і пише базу лише тоді, коли з нею проходить та сама перевірка, що й у вікні. Субагент, байти й права якого дорівнюють файлу старого кита, — китовий і оновиться. `"unresolved"` у виводі — субагенти, змінені поза китом: для кожного власник обирає залишити живу копію (`KEEP_LIVE_AGENTS="researcher.md"`) чи взяти версію кита (`TAKE_KIT_AGENTS="worker.md"`), і блок повторюють. «Засів субагентів не вдався» — причина в рядку `помилка засіву субагентів`. Якщо база вже є, а перевірка все одно бачить конфлікти, це правки власника поверх бази кита: засів її не доповнює, тож передай вивід розробникові комплекту.
   - Резервні копії й точний snapshot (крок 3). Snapshot уже містить обидва CLI (префікси, точні версії, binaries, hashes і відновлюваний payload) та `settings.json`. Саме з нього повертаються старі CLI й модель, а не повторним встановленням із мережі. Перевір його readback до будь-якої зміни; не перевірено — стоп.
4. Вікно обслуговування (крок 4, а з корпоративним модулем і 4a). Це license preflight, пауза корпоративних workers і порожня черга власника, блокування перезапуску й ще до зупинки служби власна умова старту в systemd (`zy-novsky-transaction.conf`), вимкнені керовані cron, timers і triggers (healthcheck, `/unstick`, limit recovery, relogin), lifecycle barrier і зупинка служби. Потім доказ, що спроба `systemctl start` лишає її `inactive` і що не лишилося жодного процесу Claude, poller, worker чи допоміжної служби.
5. Лише тепер, у цьому ж вікні. Три зміни незалежні: кожну роби окремо й лише тоді, коли потрібна саме вона. Блоки нижче самі перевіряють версію й нижчу за перевірену лише піднімають; новішу, на якій агент відповідає, лишають.

   Claude Code — лише коли встановлено версію, нижчу за `2.1.288`:

   ```bash
   have=$(runuser -u claude -- "$STAGED_KIT/assets/lib/install-env" /home/claude npm ls -g --prefix /home/claude/.local --depth 0 2>/dev/null | grep -oE 'claude-code@[0-9.]+' | cut -d@ -f2)
   if [ -z "$have" ]; then echo "Claude Code у /home/claude/.local не знайдено — стоп"
   elif [ "$(printf '%s\n%s\n' "$have" 2.1.288 | sort -V | head -n1)" != 2.1.288 ]; then
     runuser -u claude -- "$STAGED_KIT/assets/lib/install-env" /home/claude \
       npm install -g --prefix /home/claude/.local @anthropic-ai/claude-code@2.1.288
   else echo "Claude Code $have лишається"; fi
   ```

   Codex CLI — лише коли є `/home/claude/.npm-global/bin/codex` і його версія нижча за `0.156.0`:

   ```bash
   have=$(runuser -u claude -- "$STAGED_KIT/assets/lib/install-env" /home/claude npm ls -g --prefix /home/claude/.npm-global --depth 0 2>/dev/null | grep -oE 'codex@[0-9.]+' | cut -d@ -f2)
   if [ ! -e /home/claude/.npm-global/bin/codex ] || [ -z "$have" ]; then echo "Codex не встановлено — нічого не ставлю"
   elif [ "$(printf '%s\n%s\n' "$have" 0.156.0 | sort -V | head -n1)" != 0.156.0 ]; then
     runuser -u claude -- "$STAGED_KIT/assets/lib/install-env" /home/claude \
       npm install -g --prefix /home/claude/.npm-global @openai/codex@0.156.0
   else echo "Codex $have лишається"; fi
   ```

   - Встановлюй саме ці версії, ніколи не `latest`.
   - Модель — лише коли в `settings.json` не `"claude-opus-5-5[1m]"` і власник не обрав іншу свідомо: у `/home/claude/.claude/settings.json` заміни лише поле `"model"` на `"claude-opus-5-5[1m]"` від імені `claude`, зберігши валідний JSON і решту налаштувань. Зміна самої моделі CLI не встановлює.
   - Повтори `update-agent-clis --check` і план кроку 1a: план має бути той самий, що в пункті 2.
   - Невдача, зокрема недоступний npm: старі версії з мережі не перевстановлюй. Поверни CLI й `settings.json` зі snapshot за кроком 7, поки блокування, умова старту й вимкнені triggers на місці. Умову старту зніми лише перед єдиним стартом старого агента, доведи його справжню відповідь і лише після цього вмикай завдання назад.
6. Комплект: крок 5 (`update.sh` у maintenance), потім перевірка за кроком 6 — разом із їхніми корпоративними частинами, якщо модуль є. Справжнє повідомлення й рівно одна відповідь у Telegram обов'язкові. Будь-яка невдача — відкат за кроком 7: він повертає і комплект, і CLI, і модель.
7. Квитанції. Оновлення саме переводить агента на `receiver` (з 01.11.2026; режим, який оператор явно передав установнику, лишається). Після успішного оновлення перевір: `sudo /opt/claude-tg-starter/scripts/receipts-switch status`. Якщо там усе ж `shadow` або `guard`, запропонуй власникові перехід за `RECEIPTS_UPGRADE.md`: спершу `sudo DRY_RUN=1 /opt/claude-tg-starter/scripts/receipts-switch receiver`, потім та сама команда без `DRY_RUN`, далі за бажанням `live on`. Інструмент сам зберігає попередній стан у `/root/backups/` і друкує команду повернення. Повернення — `receipts-switch live off` і `receipts-switch shadow`; ходи, відповіді й черга не губляться.

**Звіт власникові:** що оновлено, які версії CLI і модель тепер, що лишилося за ним (конфлікти, квитанції) і як повернути попередній стан.

## Перевір спочатку ZIP-оновлення: лише той самий продукт

Ця точка входу виконує **узгодження того самого продукту** для
`starter` (Novsky Starter). Це не перевстановлення й не
міграція. Заявленим джерелом оновлень архіву має бути
`https://github.com/kgnvsk/claude-tg-starter.git`.

### 1. Перевір архів, перш ніж торкатися сервера

Прочитай ці файли з нового архіву саме в такому порядку:

1. `RELEASE.json`
2. `PRODUCT.json`
3. `UPDATE_CHANGELOG.md`
4. `UPGRADING.md`
5. `VERIFY.md`

Вимагай повний, незмінений архів із узгодженими metadata релізу й продукту.
Відхиляй відсутній файл, некоректну ідентичність, неочікуване символьне
посилання чи будь-який збій перевірки цілісності. `productId` архіву має
точно дорівнювати `starter`.

### 1a. Класифікуй керовані файли до будь-якої мутації

Визнач абсолютний шлях до перевіреного нового архіву як `STAGED_KIT`, а потім
від імені `claude` виконай read-only план:

```bash
runuser -u claude -- "$STAGED_KIT/assets/bin/update-safety-check" plan   --home /home/claude   --kit "$STAGED_KIT"   --policy "$STAGED_KIT/assets/product/managed-runtime.json"   --baseline /home/claude/.claude/product/managed-runtime-baseline.json   --owner claude   --json
```

`managed-runtime-baseline.json` містить hashes останньої прийнятої версії
комплекту після підстановки профілю конкретного агента, а не hashes сирих
шаблонів чи поточних живих файлів. Тому трьохстороннє порівняння
відрізняє зміну власника від зміни нового комплекту. Наприклад, локальну Whisper
замість OpenAI API треба автоматично зберегти, якщо новий комплект не змінював
той самий файл. Якщо обидві версії змінили той самий шлях, план має завершитися
зі статусом `blocked` до будь-якої мутації. Не роби копій `.my`, не відновлюй
файли поверх нового комплекту вручну й не підмінюй контрольну базу живими
hashes.

Для legacy-інсталяції без контрольної бази спочатку збережи й перевір старий
довірений kit у `TRUSTED_OLD_KIT`. Лише якщо його `productId` збігається з живим
продуктом і він є точною встановленою версією, одноразово виконай:

```bash
runuser -u claude -- "$STAGED_KIT/assets/bin/update-safety-check" seed   --home /home/claude   --kit "$TRUSTED_OLD_KIT"   --policy "$TRUSTED_OLD_KIT/assets/product/managed-runtime.json"   --baseline /home/claude/.claude/product/managed-runtime-baseline.json   --owner claude   --json
```

Після `update-safety-check seed` повтори `update-safety-check plan` проти
`STAGED_KIT`. Якщо старої точної версії немає або план заблокований, зупинися й
попроси ручний diff/merge; не запускай installer/update.

Installer застосовує керовані файли з відкладеним оновленням контрольної бази й
приймає новий baseline лише після успішних `memory-doctor` та `skill-doctor`.
Тому не записуй baseline вручну між застосуванням файлів і фінальними
перевірками.

### 2. Досліди живу інсталяцію лише для читання

До будь-якої зміни перевір власника файлів, символьні посилання, стан Git,
службу й drop-ins, процеси, transport, managed drift, вільне місце та metadata
встановленого продукту. Визначай живий `productId` за
`/opt/claude-tg-starter/PRODUCT.json`, якщо файл існує. Для legacy
installation відсутній кореневий файл дозволено лише тоді, коли
`/home/claude/.claude/product/runtime.json` або
`/opt/claude-tg-starter/assets/product/runtime.json` однозначно визначає той
самий продукт. Суперечливі metadata або невідповідність productId — жорстка
зупинка.

Автоматичне узгодження підтримує рівно таку канонічну топологію:

- HOME агента — `/home/claude`, і це не спільний HOME;
- збережена конфігурація — `/etc/claude-tg-starter/agent.env`;
- `claude-telegram.service` працює від користувача `claude` зі стандартним
  transport;
- працює рівно один стандартний Bun poller, без другого процесу Claude.

Неканонічна топологія має зупинити процес до будь-якої зміни. Зупиняйся через
кілька instances, нестандартного користувача, нестандартну службу, daemon
transport, брудний чи сторонній kit або символьне посилання, а також managed
customization, що перетинається з керованим шляхом. Керовані власні правки
потребують явного diff/merge; якщо безпечне злиття не доведено, зупинися й
запроси ручне узгодження. Ніколи не запускай другий інтерактивний процес Claude
на живому боті.


### 3. Збережи стан і створи резервні копії обох типів

Збережи сховище власника, пам’ять, цілі, секрети, правила доступу Telegram,
groups/admins, створений власником `CLAUDE.md`, власні skills/plugins/hooks
власника та некерований cron. Не виводь секрети або вміст environment.

До зміни служби чи живого комплекту виконай від `claude`
`agent-backup create` і `agent-backup verify`, щоб отримати перевірену
резервну копію без секретів. Створи один managed-work inventory з поточного й
цільового runtime manifests. Зістав поточні й цільові managed
runtime/manifests, стан systemd unit/timer, cron і таблицю процесів, щоб
inventory містив кожне кероване комплектом або продуктом завдання, worker і
довготривалу допоміжну службу, включно з ig-webhook і модулями продукту. Запиши
ідентифікатор кожної служби чи процесу, trigger і поточні стани ввімкнення,
активності та розкладу.

Окремо створи **точний root-only snapshot для відкату** живого комплекту,
конфігурації, systemd unit і drop-ins, cron та managed runtime state. Формуй
його з **точного restore manifest**, створеного до будь-якої зміни. Для кожного
шляху, який цільовий updater може створити, замінити або видалити, запиши факт
наявності чи відсутності, а також SHA-256, тип файла, ціль символьного
посилання, mode, власника й групу. Додай:

- живий kit, збережену конфігурацію та цільові managed manifests;
- `/home/claude/bin` і керовані комплектом
  `/home/claude/.claude` skills, plugins, persona, settings, runtime, index і
  state;
- керований runtime Telegram і preimage схеми `messages.db`, використовуючи
  транзакційно узгоджену резервну копію бази даних, де це доречно;
- systemd units/drop-ins, sudoers, cron і timers;
- усі глобальні інсталяції Claude Code та Codex: package prefixes, identities
  package manager, точні версії, resolved binaries і hashes.

Для кожного глобального CLI захопи відновлюваний package payload або cache й
доведи в ізольованому readback, що він відтворює записані prefix, version,
binary та hash без зміни живої інсталяції. Точний snapshot може містити
секрети: зберігай його лише для root і не надсилай у чат чи звичайні журнали.

Незалежно перевір точний snapshot на цілісність, повноту, permissions і readback
до будь-якої зміни. Переглянь snapshot archive або manifest, підтвердь наявність
кожного потрібного шляху комплекту, конфігурації, systemd/drop-in, cron і
managed state, прочитай захоплені дані, перевір локально записані hashes та
підтвердь, що snapshot і його manifest доступні лише root. Якщо будь-якої
можливої цілі зміни немає в manifest або її не можна відновити ізольовано, це
не точний rollback. Збій перевірки snapshot — жорстка зупинка: не створюй
блокування перезапуску, не зупиняй службу й не торкайся живого комплекту.

Для першого оновлення старого агента без збережених хешів персони підготуй
**окреме, доступне для читання агенту джерело старих публічних шаблонів**.
Root-only snapshot для відкату залишається приватним; не передавай його в
`NOVSKY_PREVIOUS_KIT_DIR`. З поточного перевіреного комплекту скопіюй лише
`RELEASE.json` (архіви, зібрані до 08.08.2026, його не мають — тоді без
нього), `assets/templates/CLAUDE.md.template` і `assets/product/ROLE.md` у
новий root-owned каталог поза живим kit. Каталоги мають mode `755`, файли —
`644`; жодних `.env`, токенів чи приватних даних у цій копії немає. Вкажи його
абсолютний прямий шлях у `TRUSTED_OLD_PERSONA_SOURCE` і збережи до завершення
оновлення. Новий комплект звірить кожен шаблон з опублікованими байтами цього
продукту; змінений шаблон або відредагована жива персона зупиняють оновлення
для ручного розбору. Виконай від root **до зупинки служби**:

```bash
TRUSTED_OLD_PERSONA_SOURCE="$(mktemp -d /opt/novsky-prior-persona.XXXXXX)"
chmod 755 "$TRUSTED_OLD_PERSONA_SOURCE"
install -d -m 755 "$TRUSTED_OLD_PERSONA_SOURCE/assets/templates" \
  "$TRUSTED_OLD_PERSONA_SOURCE/assets/product"
if [ -e /opt/claude-tg-starter/RELEASE.json ]; then
  install -m 644 /opt/claude-tg-starter/RELEASE.json \
    "$TRUSTED_OLD_PERSONA_SOURCE/RELEASE.json"
fi
install -m 644 /opt/claude-tg-starter/assets/templates/CLAUDE.md.template \
  "$TRUSTED_OLD_PERSONA_SOURCE/assets/templates/CLAUDE.md.template"
install -m 644 /opt/claude-tg-starter/assets/product/ROLE.md \
  "$TRUSTED_OLD_PERSONA_SOURCE/assets/product/ROLE.md"
```

Після успішного оновлення прибери тільки цю тимчасову копію публічних шаблонів.

### 4. Безпечно підготуй нову версію, а потім увійди в maintenance

Розпакуй повний архів поза живим шляхом і перевір staged tree до використання.
НІКОЛИ не розпаковуй і не копіюй архів як overlay поверх живого комплекту.
Відхиляй символьне посилання, ознаки підміни, неочікуваний файл або невдалу
перевірку.

Novsky Starter безкоштовний: ключ покупки не потрібен. Команда
`NOVSKY_PREVIOUS_KIT_DIR="$TRUSTED_OLD_PERSONA_SOURCE" bash "$STAGED_KIT/update.sh" --license-preflight` завершується без звернення
до сервісу активації й без зміни працюючого агента.

Перевірка відмовляє одразу, поки бот ще працює, агентові з увімкненим
необов'язковим модулем (`MODULE_CHANNEL_PUBLISH`, `MODULE_INSTAGRAM_DM` чи
`MODULE_YOUTUBE_COMMENTS`) або з політикою плагінів, якої немає, яка не
читається чи не збігається з цим китом. Такому оновленню потрібна окрема
перевірка змін; вікно обслуговування відмовило б так само, але вже після
зупинки бота.



Створи `/home/claude/logs/restart-hold.until` атомарно як звичайний файл без
символьних посилань, що належить `claude:claude`, із mode `0600` і коректним
майбутнім Unix timestamp.

Блокування перезапуску читають лише сторожі комплекту. У клієнта поверх них
часто стоїть власний супервізор, який про цей файл не знає: на одному боксі
такий скрипт піднімав службу кожні 5 хвилин, і оновлення падало на перевірці
зупиненої служби. Тому updater сам ставить `zz-maintenance-hold.conf` у
`/etc/systemd/system/claude-telegram.service.d/` — умову, яка прив'язує старт
до відсутності того самого `restart-hold.until`. Чужий `systemctl start` після
цього тихо нічого не робить: код повернення нульовий, unit не падає в `failed`.
Вже запущену службу drop-in не зупиняє — він забороняє лише підйом.

Updater знімає drop-in при будь-якому виході, включно з аварійним. Якщо він
усе-таки лишився, бот не залишиться лежати назавжди: коли `restart-hold.until`
протухає, healthcheck прибирає його сам, і старт знову дозволено. Але поки і
hold, і drop-in на місці, **ручний `systemctl start` теж мовчки нічого не
зробить** — якщо наприкінці транзакції служба не піднімається, перевір саме ці
два файли.

Drop-in updater живе лише поки працює сам updater, а служба зупиняється
раніше: між зупинкою й updater ідуть перевірки, а за потреби й оновлення CLI.
Тому одразу після створення `restart-hold.until`, ще до зупинки служби,
зовнішня транзакція ставить таку саму умову у власному файлі, який updater не
знімає:

```bash
install -d -m 755 /etc/systemd/system/claude-telegram.service.d
printf '[Unit]\nConditionPathExists=!/home/claude/logs/restart-hold.until\n' \
  > /etc/systemd/system/claude-telegram.service.d/zy-novsky-transaction.conf
chmod 644 /etc/systemd/system/claude-telegram.service.d/zy-novsky-transaction.conf
systemctl daemon-reload
systemctl show -p DropInPaths --value claude-telegram.service | grep -q zy-novsky-transaction.conf
```

Updater прибирає лише свій `zz-maintenance-hold.conf`. `zy-novsky-transaction.conf`
знімає тільки сама транзакція — безпосередньо перед єдиним контрольованим
стартом у кроці 6 або під час відкату за кроком 7.

Використовуючи перевірені restore manifest і managed-work inventory, захопи
точний попередній стан увімкнення, активності та розкладу, а потім **вимкни кожен
керований комплектом cron entry, systemd timer і worker trigger**. Це включає
healthcheck, `/unstick`, limit recovery, relogin/auth rescue та керовані
продуктом jobs. Блокування перезапуску має змусити `/unstick` відмовитися від зміни, а
не змагатися з оновленням.

Після вимкнення кожного trigger коректно зупини або дочекайся завершення кожної
працюючої managed job і довготривалої auxiliary service, включно з ig-webhook і
модулями продукту. Якщо будь-яку managed job або auxiliary service не вдається
зупинити чи завершити, виконай жорстку зупинку без застосування оновлення.
Lifecycle lock barrier охоплює лише учасників lifecycle lock; це додаткова
перевірка завершення, а не доказ тиші допоміжних служб.

Захоплюй lifecycle lock лише як обмежений barrier завершення: дочекайся
завершення кожної активної lifecycle job і зупинися, якщо barrier не вдається
отримати. Утримуючи barrier, виконай
`systemctl stop claude-telegram.service` і підтвердь зупинку служби та Bun
poller. Звільни lifecycle lock одразу після зупинки служби.

Перевір, що умова старту справді діє — так виглядатиме спроба чужого
супервізора підняти службу:

```bash
systemctl start claude-telegram.service
test "$(systemctl show -p ActiveState --value claude-telegram.service)" = inactive
test "$(systemctl show -p ConditionResult --value claude-telegram.service)" = no
```

Якщо служба все ж піднялася, зупини її знову й перервись: без дієвої умови
старту ні CLI, ні комплект не змінюються.

За станом systemd і
процесів доведи, що не працює жоден керований комплектом або продуктом worker
чи auxiliary service. Перевір, що до зміни живого дерева не залишилося watcher,
updater, doctor, auth helper або другого процесу Claude. Онови й повторно
перевір preimage бази Telegram із зупиненого runtime, щоб жодне прийняте
повідомлення не потрапило між резервною копією та quiescence. Невдале оновлення
preimage — жорстка зупинка. Не утримуй lifecycle lock під час оновлення.
Залишай увесь managed scheduling вимкненим під час перевірки оновлення й
будь-якого rollback. Залишай кожну auxiliary service вимкненою до перевірки
основного Telegram poller однією відповіддю. Службу має бути зупинено до
запуску будь-якого Claude CLI doctor або updater.


### 5. Узгодь підготовлений комплект

Збережи старий kit в унікальному root-only rollback path, а потім атомарно
поміняй перевірений staged kit із `/opt/claude-tg-starter`. Лише після
проходження всіх попередніх перевірок запусти цільовий updater із нового живого
комплекту у transaction-owned maintenance mode:

```bash
NOVSKY_PREVIOUS_KIT_DIR="$TRUSTED_OLD_PERSONA_SOURCE" \
  CLAUDE_UPDATE_MAINTENANCE=1 bash update.sh
```


Цей режим використовує вже перевірену staged revision і не допускає живої Git
authentication або pull. Він не змінює quiesced crontab, готує optional modules
без активації та залишає основну службу зупиненою. Узгоджуй лише
manifest-managed state й ніколи не перезаписуй збережений стан власника.

### 6. Доведи результат у живій системі

Для перевірки запусти рівно один канонічний primary poller. Maintenance updater
не мав його запускати: спочатку підтвердь, що служба зупинена й Bun poller
відсутній; якщо служба активна, вважай це невдалою перевіркою й не запускай
другу. Потім зовнішня maintenance-транзакція знімає свою умову старту (сам
`restart-hold.until` лишається до кінця перевірки) і рівно один раз запускає
службу:

```bash
rm -f /etc/systemd/system/claude-telegram.service.d/zy-novsky-transaction.conf
systemctl daemon-reload
systemctl start claude-telegram.service
```

Якщо команда не спрацювала або з’явився не один poller, другий Claude,
Telegram `409` чи concurrent polling, залиш scheduling і auxiliary services
вимкненими, не видаляй hold і переходь до відкату.

Тепер запусти root-safe strict check саме так:

```bash
runuser -u claude -- /home/claude/bin/onboarding-status --strict
```

Перевір metadata релізу й продукту, product/skill/memory doctors, збережений
стан власника, активну службу та журнали. Потім надішли один реальний запит у
Telegram і вимагай рівно одну відповідь від оновленого агента. Самого стану
systemd active недостатньо. Не повідомляй про
успіх, доки ця реальна перевірка й усі перевірки збереження не пройдуть.
Залишай scheduling вимкненим, а блокування перезапуску чинним протягом цієї перевірки.

Лише після успішної відповіді від одного poller узгодь збережені роботи,
вибрані і поточним, і цільовим станом, із цільовими визначеннями та попередньою
політикою ввімкнення, активності й розкладу. Роботи лише з цільового стану
підкоряються цільовій політиці; роботи лише з поточного стану залишаються
виведеними з експлуатації. Віднови scheduling останнім, перевір отримані
auxiliary services і schedules за захопленими inventory та target manifest, а
потім видали hold і повідом про успіх. Повний попередній стан відновлюється
лише під час rollback.

### 7. Відкоть кожну невдалу перевірку

Після будь-якої невдалої перевірки застосування або результату залишай весь
managed scheduling вимкненим і зупини новий runtime. Атомарно віднови старий
kit та кожен запис manifest, включно із записаною відсутністю, збереженою
конфігурацією, managed runtime, preimage бази Telegram,
systemd/drop-ins/sudoers і `/home/claude/bin`. Віднови записані package
prefixes, точні версії, binaries і payloads Claude Code/Codex, а потім перевір
відновлені hashes, modes, owners і groups до запуску рівно одного канонічного
primary poller та повторення реальної перевірки запиту й відповіді в Telegram.
Цей старт іде так само, як у кроці 6: спершу зніми `zy-novsky-transaction.conf`
і виконай `systemctl daemon-reload` — до того умова тримає відновлену службу
зупиненою.
Для цієї перевірки залишай auxiliary services і schedules вимкненими. Після її
успіху віднови точний попередній стан увімкнення й активності допоміжних служб, а потім
останнім віднови точний попередній scheduling і перевір обидва стани за
inventory до видалення hold. Зберігай старий kit та обидві резервні копії, доки
не пройде кожна перевірка rollback.


## Міграція наявної інсталяції Premium

Звичайний updater не змінює керовану політику plugins. Якщо в цього продукту
вона інша, ніж у встановленого Premium (зараз так у кожного рольового
продукту), перевірка ліцензії з кроку 4 відмовляє ще до зупинки служби з
`plugin policy/contract migration requires a separate reviewed procedure`.
Тоді службу не зупиняй і комплект не міняй: такий перехід потребує окремої
перевіреної процедури з власним планом відкату.

Цей явний перехід ідентичності відокремлений від перевірки рівності продукту,
але має увійти до **тієї самої транзакції від резервної копії до quiescence**,
описаної вище. Перевір обидві ідентичності, вимагай канонічне чисте джерело
Premium, створи й перевір обидві резервні копії та точний restore manifest,
установи блокування перезапуску й переконайся, що весь керований комплектом scheduling
вимкнено. Заверши активні роботи з lifecycle lock, зупини службу, звільни lock
і доведи, що службу та живий poller зупинено. Жоден живий poller не може
працювати під час quiescence, змін міграції або застосування updater. Керовані
workers і допоміжні служби також залишаються вимкненими протягом цих етапів.

Лише після цих перевірок можна викликати `scripts/clone-product.sh` із
дистрибутива цього продукту з `--migrate-from-premium`. Helper готує новий
checkout поруч із живим шляхом, атомарно міняє їх місцями та зберігає старе
дерево як `/opt/claude-tg-starter.premium-backup.*`. Поки scheduling
залишається вимкненим і живого poller немає, запускай цільовий updater лише в
цій захищеній транзакції:

```bash
cd /opt/claude-tg-starter
CLAUDE_UPDATE_MAINTENANCE=1 bash update.sh
```

Для перевірки або відкату запусти рівно один канонічний poller, поки всі
допоміжні служби й керовані triggers залишаються вимкненими. Надішли один
реальний запит у Telegram і вимагай рівно одну відповідь; використовуй той
самий poller і ніколи не запускай другий.

Updater узгоджує навички, plugins, допоміжні інструменти, необов’язкові модулі й
керований role prompt. Перевір живу Telegram-відповідь, перш ніж видаляти
каталог `premium-backup`, а потім віднови попередній scheduling останнім, як
вимагає транзакція.

Оновлення збіжне: воно зберігає дані й секрети власника у
`/home/claude` та `/etc/claude-tg-starter`, узгоджуючи лише керований
комплектом runtime state. Явно підтримувана міграція Premium-to-role не
дозволяє міграцію role-to-role або role-to-Premium.
