# Оновлення Novsky Starter

- Реліз: `2026-12-06.806823f7b261`
- Продукт: `starter` — Novsky Starter
- Ревізія вихідного комплекту: `806823f7b2611f6d32b5e54a04ed96419a460be5`
- Дата релізу: `2026-12-06`
- Режим оновлення: `reconcile-existing`; пакет дозволено застосовувати лише до
  того самого `productId`.

Цільовий стан визначає авторитетний маніфест продукту `starter`. Машинний опис цільового продукту міститься у
`PRODUCT.json`; `assets/product/runtime.json`,
`assets/product/managed-skills.json`, `assets/product/managed-plugins.json`
та `assets/product/managed-runtime.json` деталізують керовані складові. Не
визначай склад продукту за рекламним текстом або старими файлами інсталяції.

## Що змінилось у цьому релізі

Дослівна історія ревізій вихідного комплекту —
не перелік можливостей цього продукту. Заголовки можуть стосуватися інших
продуктів; точний склад цього пакета наведено нижче.

    Independent review of the tenth pass: the comments say what the shared reads give and that the CLI may fork a part after the decision
    Tenth Codex review of the narrow rules: a decision carries the start of its run, a part takes one of a run started less than 0.4 s before it and read by 4.6 s of that run, tg-context-inject that recorded one ends no sooner than 0.5 s from its start, the parts read at the same moments; getChat's failures other than transport stay loud
    Ninth Codex review of the narrow rules: a decision from the fork's tick, tg-context-inject ends after the tick it decided in, the commit only inside the deadline; the parts stop waiting before tg-context-inject's cancel; an upload's answer cut short is unknown
    Eighth Codex review of the narrow rules: a hook counts from the shell's fork, a decision only from the tick after it, the commit waits only for what is left, an answer cut short is uncertain
    Seventh Codex review of the narrow rules: a part's run counts from its fork, a notice no decision proves takes no rules away, senders follow no redirect
    Sixth Codex review of the narrow rules: a task's notice decided in its own turn after the context, a notice sent to no request takes no rules away
    Fifth Codex review of the narrow rules: a task's return or stop gets the rules of where it is told to answer
    Fourth Codex review of the narrow rules: a task's return gets its request's rules, a restart's first message opens a turn of the new run, a set is followed only whole, the owner's notice reads Telegram's own refusal
    Narrow rules: the pointer test lets the owner's notice end before its home goes, and a test's comment says how the parts render now
    Third Codex review of the narrow rules: rules only for a proven conversation, each part renders on its own with its set's mark, the owner notice reaches groups and never goes twice
    Second Codex review of the narrow rules: the turn's conversation from the receiver's ledger, one render per event in the hook's time, a notice kept only once it reached the owner
    Codex review of the narrow rules in parts: one render per event, a proven route, failures said
    Rules by scope reach every turn whole in parts: a conversation's narrower rules get 35 000 characters instead of 6 000

Перелік складено з комітів комплекту між попереднім релізом і цим. Ревізію для
`git` беріть із поля «Ревізія вихідного комплекту» вище: мітка релізу — це не
git-об'єкт, і `git cat-file` на неї не спрацює.

Це історія спільного репозиторію: коміти можуть згадувати інші продукти або
вилучені навички. Точний склад цього пакета наведено нижче.

## Точний склад продукту

### Вбудовані навички

- `backup-recovery`
- `research`

### Зовнішні навички

- немає

### Функції

- `browser`

Перелік вище згенеровано безпосередньо з маніфесту цього продукту. Не додавай
навички або функції, яких немає у цих списках.

## Що покращено

1. Надійність відповідей у Telegram та Stop guard: коректніше завершується
   поточна робота, а зупинка не породжує прихований другий процес.
2. Точне й обмежене відновлення після підтвердженого ліміту сесії; повтори та
   рестарти мають жорстку межу й не маскують інший клас помилки.
3. Команди `/fix` і `/unstick` дають власнику безпечний діагностичний шлях
   для завислої або перерваної сесії.
4. Пам’ять поєднує семантичний пошук і пошук за ключовими словами, не
   замінюючи джерело пам’яті новою порожньою базою.
5. Нагадування та послідовності зберігаються довговічно й відновлюються після
   штатного рестарту.
6. Запланований worker детерміновано фільтрує та виконує заплановані завдання,
   не запускаючи другий блокуючий процес Claude.
7. Посилено transport, history, стан очікування і захист від дубльованої доставки
   повідомлень.

Це оновлення **не** виправляє автоматично помилки billing, auth або overload і
не дозволяє сліпу перевстановку чи overlay поверх живого дерева. Для цих станів
потрібна явна діагностика, а не цикл рестартів.

## ЗБЕРЕГТИ

Під час узгодження зберігай без перезапису:

- Novsky Vault, пам’ять, `USER.md`, цілі й інші дані власника у
  `/home/claude/obsidian-vault/`;
- створений власником текст у `CLAUDE.md`;
- `/etc/claude-tg-starter/agent.env`;
- Telegram env, секрети, правила доступу, групи, адміністраторів та інші
  налаштування каналу власника;
- власні skills, plugins, hooks і permissions власника поза керованим каталогом
  цього manifest;
- некеровані записи cron.

Ніколи не розкривай секрети в журналах, diff, звітах або чаті. Збереження не
означає сліпо копіювати все назад: до застосування будь-якої зміни класифікуй
кожен шлях як керований власником або manifest.

## КЕРОВАНЕ / УЗГОДЖЕННЯ

Узгоджуй із цільовим станом цього пакета лише kit binaries, product
persona/policy, керовані manifest skills, plugins, runtime, hooks, cron entries
і golden Telegram runtime. Джерела правди — `PRODUCT.json` та перелічені вище
керовані JSON projections.

Звичайне оновлення зберігає встановлені Claude/Codex CLI та кеш плагінів.
Перед першою мутацією `update.sh` вимагає байтової тотожності встановленої й
нової managed-plugin policy та plugin contract, незмінності зафіксованого
upstream Telegram і успішної локальної перевірки наявних плагінів. Перевірений
golden Telegram може оновитися без заміни плагіна чи його marketplace.
Воно не оновлює marketplace чи plugin через CLI. Зміна цих контрактів потребує
окремої перевіреної міграції зі знімком і відкатом, а не звичайного `update.sh`.

Запланований worker повинен використовувати детерміноване виконання та
фільтрування scheduled-worker і не запускати другий блокуючий процес Claude.

Будь-яка власна зміна в керованому шляху або під керованою назвою потребує
явного diff/merge. Якщо безпечне злиття не можна довести, це жорстка зупинка:
нічого не перезаписуй і надай власникові короткий очищений diff для ручної
перевірки.

## КАНОНІЧНА ТОПОЛОГІЯ

Автоматичне узгодження дозволено лише для одного канонічного instance:

- HOME агента — `/home/claude`;
- збережений env — `/etc/claude-tg-starter/agent.env`;
- служба — `claude-telegram.service` зі стандартним користувачем і transport;
- існує рівно один стандартний Bun poller без другого процесу Claude або poller.

Визначай поточний `productId` за встановленими/runtime metadata. Відсутній
legacy `/opt/claude-tg-starter/PRODUCT.json` сам по собі не є збоєм, якщо
узгоджені `/home/claude/.claude/product/runtime.json` або
`/opt/claude-tg-starter/assets/product/runtime.json` однозначно підтверджують
ідентичність.

## ЖОРСТКІ ЗУПИНКИ

Зупинися **до будь-якої зміни**, якщо виконується хоча б одна умова:

- поточний `productId` відрізняється від `starter` або джерела
  metadata суперечать одне одному;
- HOME спільний, топологія містить кілька instances або service/user/transport
  нестандартні;
- дерево комплекту брудне, стороннє або є символьним посиланням;
- збережений env, SSH або перевірена резервна копія недоступні;
- існує другий процес poller/Claude або немає рівно одного стандартного Bun
  poller;
- власні правки перетинають керований шлях чи назву, а безпечне злиття не
  доведено;
- plugin policy/contract або зафіксоване джерело Telegram не збігаються з установленими
  або локальна перевірка встановлених плагінів не пройшла;
- архів неповний, пошкоджений, підмінений або не проходить перевірку цілісності.

Жорстка зупинка означає: не запускай installer/update, не зупиняй службу й не
торкайся живого дерева. Поверни лише очищене пояснення без секретів.

## БЕЗПЕЧНА ПОСЛІДОВНІСТЬ ОНОВЛЕННЯ

1. Виконай повністю read-only preflight для identity, topology, ownership,
   symlinks, git state, processes, service/drop-ins, transport, managed drift,
   free space та package integrity.
2. Створи й перевір `agent-backup` без секретів. Окремо створи точний
   root-only snapshot живого комплекту, config, systemd unit/drop-ins, cron і
   managed runtime state. Цей snapshot може містити чутливі дані, тому ніколи
   не надсилай його в чат або звичайні журнали.
3. Установи чинне блокування перезапуску, а потім зупини службу. Не утримуй lifecycle
   lock під час оновлення.
4. Розпакуй свіжий архів поза живим шляхом, перевір його й окремо підготуй нове
   дерево. Overlay заборонено. Атомарно поміняй каталоги місцями, зберігши
   старий kit для rollback.
5. Запусти цільову команду
   `CLAUDE_UPDATE_MAINTENANCE=1 bash update.sh` із нового комплекту. Вона має
   використовувати перевірену staged revision без живої Git authentication або
   pull, узгоджувати лише manifest-managed state і нічого не змінювати у
   ЗБЕРЕГТИ.

## ПЕРЕВІРКА

Кожна перевірка після оновлення обов’язкова:

- `PRODUCT.json` та встановлені/runtime metadata підтверджують product/release;
- product, skill і memory doctors працюють успішно, а
  `onboarding-status --strict` завершується успішно;
- працює рівно один стандартний Bun poller і немає другого процесу Claude;
- журнали не містять Telegram `409` або concurrent polling;
- один реальний запит у Telegram отримує рівно одну коректну відповідь;
- збережені memory, USER, goals, secrets/access/groups/admins і власний стан
  власника лишилися неушкодженими.

Фінальний очищений звіт може містити лише категорії `installed`, `preserved`,
`skipped` і `manual-review` та результати перевірок. Ніколи не додавай
секрети або повний вміст environment.

## ВІДКАТ

Якщо будь-яка перевірка не пройшла, не продовжуй із частковим станом. Зупини
новий runtime, атомарно поверни старий kit, віднови точні
config/runtime/systemd/drop-ins/cron state з root-only snapshot, видали блокування
перезапуску, запусти одну канонічну службу й повтори перевірку реальної відповіді в
Telegram. Не видаляй старий kit або snapshot, доки ця відповідь не буде
успішною.
