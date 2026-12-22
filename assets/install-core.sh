#!/usr/bin/env bash
# Deterministic, non-destructive core install for Ubuntu VPS deployments.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "FATAL: install-core потрібно запускати від root" >&2; exit 1; }
# BEGIN owner freeze preflight
# The owner froze kit updates on this server: refuse before any licence call,
# package work or managed write. A symlink (even a dangling one) or any other
# non-regular marker refuses unopened; a regular one shows its first 2000 bytes.
UPDATES_FROZEN=/etc/claude-tg-starter/updates-frozen
if [ -L "$UPDATES_FROZEN" ] || [ -e "$UPDATES_FROZEN" ]; then
  FROZEN_REASON=""
  if [ ! -L "$UPDATES_FROZEN" ] && [ -f "$UPDATES_FROZEN" ]; then
    FROZEN_REASON="$(head -c 2000 -- "$UPDATES_FROZEN" 2>/dev/null || true)"
  fi
  echo "FATAL: оновлення кита на цьому сервері заморожено власником${FROZEN_REASON:+: $FROZEN_REASON}" >&2
  exit 3
fi
# END owner freeze preflight
KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PRODUCT_CONFIG="$KIT/assets/lib/product-config.py"
CLAUDE_UPDATE_MAINTENANCE="${CLAUDE_UPDATE_MAINTENANCE:-0}"
case "$CLAUDE_UPDATE_MAINTENANCE" in
  0|1) ;;
  *)
    echo "FATAL: CLAUDE_UPDATE_MAINTENANCE має дорівнювати 0 або 1" >&2
    exit 1
    ;;
esac
export CLAUDE_UPDATE_MAINTENANCE

product_has_feature() {
  local status=0
  python3 "$PRODUCT_CONFIG" has-feature "$1" || status=$?
  if [ "$status" -eq 2 ]; then
    echo "FATAL: конфігурація продукту некоректна" >&2
    exit 2
  fi
  return "$status"
}

# Instance identity. AGENT_USER=claude (default) is the primary agent with the
# historical unit name; any other value installs an ADDITIONAL instance on the
# same box (own unix user, home, crontab, unit claude-telegram@<user>.service) —
# this is how a team runs N parallel bots on one server.
AGENT_USER="${AGENT_USER:-claude}"
printf '%s' "$AGENT_USER" | grep -Eq '^[a-z][a-z0-9-]{0,30}$' \
  || { echo "FATAL: некоректне значення AGENT_USER '$AGENT_USER'" >&2; exit 1; }
case "$AGENT_USER" in
  root|claude-browser|streampost)
    echo "FATAL: значення AGENT_USER '$AGENT_USER' зарезервовано" >&2; exit 1 ;;
esac
H=/home/$AGENT_USER
# Owner, 05.10.2026: receipts are the kit's foundation. Taken before this run writes anything: a new agent starts with
# the receiver deciding delivery and the whole agent on the live engines. Owner, 01.11.2026: an agent that already
# runs moves to the receiver on its update too (its engines stay as they are); RECEIPTS_UPGRADE.md covers the rest.
NEW_AGENT=0
[ -e "$H/.claude/product/runtime.json" ] || [ -e "$H/CLAUDE.md" ] || [ -e "$H/.claude/channels/telegram/messages.db" ] \
  || NEW_AGENT=1
NOVSKY_ALLOW_PINNED_LEGACY_SHARED_CONTEXT="${NOVSKY_ALLOW_PINNED_LEGACY_SHARED_CONTEXT:-0}"
case "$NOVSKY_ALLOW_PINNED_LEGACY_SHARED_CONTEXT" in
  0|1) ;;
  *) echo "FATAL: некоректний режим резервного контексту" >&2; exit 1 ;;
esac
legacy_context_args=()
if [ "$NOVSKY_ALLOW_PINNED_LEGACY_SHARED_CONTEXT" = 1 ]; then
  if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ] || [ "$AGENT_USER" != "claude-8709793308" ]; then
    echo "FATAL: старий спільний контекст дозволено лише для обслуговування тестового агента" >&2
    exit 1
  fi
  legacy_context_args+=(--allow-pinned-legacy-shared-context)
fi
CONFIG_DIR=/etc/claude-tg-starter
if [ "$AGENT_USER" = claude ]; then
  AGENT_SERVICE=claude-telegram.service
  CONFIG_FILE=$CONFIG_DIR/agent.env
  SUDOERS_FILE=/etc/sudoers.d/claude-telegram-heal
else
  AGENT_SERVICE="claude-telegram@$AGENT_USER.service"
  CONFIG_FILE=$CONFIG_DIR/agent-$AGENT_USER.env
  SUDOERS_FILE=/etc/sudoers.d/claude-telegram-heal-$AGENT_USER
fi

# The owner's Telegram username is informational only: rights come from the numeric
# ID, and not every owner has a username at all. It may be empty.
for name in AGENT_NAME OWNER_NAME OWNER_CHAT_ID BOT_USERNAME TIMEZONE TELEGRAM_BOT_TOKEN; do
  [ -n "${!name:-}" ] || { echo "FATAL: обов’язкову змінну середовища $name не задано" >&2; exit 1; }
done

OPENAI_API_KEY="${OPENAI_API_KEY:-}"
MEMORY_EMBEDDINGS_OPENAI_INPUT="${MEMORY_EMBEDDINGS_OPENAI:-}"
MEMORY_EMBEDDINGS_OPENAI="${MEMORY_EMBEDDINGS_OPENAI:-disabled}"   # with a key: on, see semantic_memory_default
RECALL_API_KEY="${RECALL_API_KEY:-}"
RECALL_REGION_INPUT="${RECALL_REGION:-}"   # explicit operator value this run, if any
RECALL_REGION="${RECALL_REGION:-eu-central-1}"
TG_DELIVERY_AUTHORITY_INPUT="${TG_DELIVERY_AUTHORITY:-}"   # explicit operator value this run, if any
TG_DELIVERY_AUTHORITY="${TG_DELIVERY_AUTHORITY:-shadow}"
CALENDAR_EMAIL="${CALENDAR_EMAIL:-}"
OWNER_EMAIL="${OWNER_EMAIL:-}"
VAULT_LOCALE="${VAULT_LOCALE:-en-US}"
OWNER_NOTICE_LOCALE="${OWNER_NOTICE_LOCALE:-uk}"
case "$OWNER_NOTICE_LOCALE" in
  uk|ru|pl|en) ;;
  *) echo "FATAL: OWNER_NOTICE_LOCALE має бути uk, ru, pl або en" >&2; exit 1 ;;
esac
if [ -z "${VOICE_SETUP_STATUS:-}" ]; then
  if [ -n "$OPENAI_API_KEY" ]; then
    VOICE_SETUP_STATUS=configured
  else
    VOICE_SETUP_STATUS=deferred
  fi
fi
ADDITIONAL_ADMIN_CHAT_IDS="${ADDITIONAL_ADMIN_CHAT_IDS:-}"
ALERT_COPY_CHAT_IDS="${ALERT_COPY_CHAT_IDS:-}"
if [[ -n "$ALERT_COPY_CHAT_IDS" && ! "$ALERT_COPY_CHAT_IDS" =~ ^[1-9][0-9]*(,[1-9][0-9]*)*$ ]]; then
  echo "FATAL: ALERT_COPY_CHAT_IDS має містити Telegram chat ID через кому" >&2
  exit 1
fi
TG_DROP_PENDING_ON_BOOT="${TG_DROP_PENDING_ON_BOOT:-0}"
TG_CORPORATE_SESSIONS="${TG_CORPORATE_SESSIONS:-0}"
case "$TG_CORPORATE_SESSIONS" in
  0|1) ;;
  *)
    echo "FATAL: TG_CORPORATE_SESSIONS має бути 0 або 1" >&2
    exit 1
    ;;
esac
MODULE_DESIGN_PACK="${MODULE_DESIGN_PACK:-0}"
MODULE_CHANNEL_PUBLISH="${MODULE_CHANNEL_PUBLISH:-0}"
MODULE_SOCIAL_BROWSER="${MODULE_SOCIAL_BROWSER:-0}"
MODULE_TRANSPORT_DAEMON="${MODULE_TRANSPORT_DAEMON:-0}"
MODULE_VAULT_WEB="${MODULE_VAULT_WEB:-0}"
MODULE_INSTAGRAM_DM="${MODULE_INSTAGRAM_DM:-0}"
MODULE_YOUTUBE_COMMENTS="${MODULE_YOUTUBE_COMMENTS:-0}"
# Corporate sessions are part of the product, so the module is on by default.
# 0 keeps an installation that never activated corporate routing on a host
# that cannot give the agent user namespaces; once activated it cannot be skipped.
MODULE_TELEGRAM_CORPORATE="${MODULE_TELEGRAM_CORPORATE:-1}"
CHANNEL_ID="${CHANNEL_ID:-}"
SITE_PASSWORD="${SITE_PASSWORD:-}"
DEPLOY_DATE="$(date +%F)"

# On maintenance the saved flags describe existing installations. Keep them
# even if this product omits a feature. The background list checks eligibility.
if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ] && [ "$MODULE_INSTAGRAM_DM" = 1 ] && ! product_has_feature instagram-dm; then
  echo "INFO: модуль Instagram DM недоступний у цьому продукті; вимикаю його"
  MODULE_INSTAGRAM_DM=0
fi
if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ] && [ "$MODULE_CHANNEL_PUBLISH" = 1 ] && ! product_has_feature channel-publishing; then
  echo "INFO: публікація в канал недоступна в цьому продукті; вимикаю її"
  MODULE_CHANNEL_PUBLISH=0
fi
if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ] && [ "$MODULE_YOUTUBE_COMMENTS" = 1 ] && ! product_has_feature youtube-comments; then
  echo "INFO: модуль коментарів YouTube недоступний у цьому продукті; вимикаю його"
  MODULE_YOUTUBE_COMMENTS=0
fi
if [ "$MODULE_TELEGRAM_CORPORATE" = 1 ] && ! product_has_feature telegram-corporate-sessions; then
  MODULE_TELEGRAM_CORPORATE=0
fi
if [ "$MODULE_TELEGRAM_CORPORATE" != 1 ] && product_has_feature telegram-corporate-sessions; then
  CORPORATE_ACTIVATION_MARKER="$H/.claude/channels/telegram/corporate-isolation-activated"
  if [ -e "$CORPORATE_ACTIVATION_MARKER" ] || [ -L "$CORPORATE_ACTIVATION_MARKER" ]; then
    echo "FATAL: корпоративну ізоляцію вже активовано — MODULE_TELEGRAM_CORPORATE=0 неприпустимий" >&2
    exit 1
  fi
  echo "INFO: MODULE_TELEGRAM_CORPORATE=0 — корпоративний модуль не встановлюється, корпоративний режим лишається вимкненим"
fi
if [ "$MODULE_CHANNEL_PUBLISH" = 1 ]; then
  [[ "$CHANNEL_ID" =~ ^-100[0-9]{6,}$ ]] || {
    echo "FATAL: для публікації CHANNEL_ID має виглядати як -100..." >&2
    exit 1
  }
fi
# BEGIN principal input
# Owner, 23.11.2026: the CEO owns every agent of his company; an agent made for a department head names him here. He
# works with it as its superadministrator in his own company chat and gets its daily broadcasts, so it needs company
# mode: without it a superadministrator closes the bot to everyone but the owner. Empty keeps the agent its owner's.
PRINCIPAL_CHAT_ID="${PRINCIPAL_CHAT_ID:-}"
PRINCIPAL_NAME="${PRINCIPAL_NAME:-}"
PRINCIPAL_TG_USERNAME="${PRINCIPAL_TG_USERNAME:-}"
PRINCIPAL_ROLE="${PRINCIPAL_ROLE:-}"
# His own Google account: the day's calendar goes to him only when CALENDAR_EMAIL is this address.
PRINCIPAL_EMAIL="${PRINCIPAL_EMAIL:-}"
PRINCIPAL_SETTINGS=""
principal_line() {  # one printable line of at most 80 characters, in any locale
  python3 -c 'import sys; v = sys.argv[1]; sys.exit(0 if v.strip() and len(v) <= 80 and v.isprintable() else 1)' "$1"
}
if [ -n "$PRINCIPAL_CHAT_ID$PRINCIPAL_NAME$PRINCIPAL_TG_USERNAME$PRINCIPAL_ROLE$PRINCIPAL_EMAIL" ]; then
  [ "$MODULE_TELEGRAM_CORPORATE" = 1 ] && [ "$TG_CORPORATE_SESSIONS" = 1 ] || {
    echo "FATAL: PRINCIPAL_* — агент для керівника працює лише в режимі компанії: потрібні модуль компанії й TG_CORPORATE_SESSIONS=1" >&2
    exit 1
  }
  [[ "$PRINCIPAL_CHAT_ID" =~ ^[1-9][0-9]{0,19}$ ]] && [ "$PRINCIPAL_CHAT_ID" != "$OWNER_CHAT_ID" ] || {
    echo "FATAL: PRINCIPAL_CHAT_ID має бути Telegram chat ID керівника — додатне ціле число, інше, ніж у власника" >&2
    exit 1
  }
  principal_line "$PRINCIPAL_NAME" || {
    echo "FATAL: PRINCIPAL_NAME — ім’я керівника одним рядком, до 80 знаків" >&2
    exit 1
  }
  [[ "$PRINCIPAL_TG_USERNAME" =~ ^([A-Za-z0-9_]{5,32})?$ ]] || {
    echo "FATAL: PRINCIPAL_TG_USERNAME — username керівника в Telegram без @: 5–32 латинські літери, цифри або _" >&2
    exit 1
  }
  [ -z "$PRINCIPAL_ROLE" ] || principal_line "$PRINCIPAL_ROLE" || {
    echo "FATAL: PRINCIPAL_ROLE — посада керівника одним рядком, до 80 знаків" >&2
    exit 1
  }
  [ -z "$PRINCIPAL_EMAIL" ] || { [ "${#PRINCIPAL_EMAIL}" -le 254 ] \
    && [[ "$PRINCIPAL_EMAIL" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]]; } || {
    echo "FATAL: PRINCIPAL_EMAIL — пошта Google-акаунта керівника, наприклад maria@example.com" >&2
    exit 1
  }
  PRINCIPAL_SETTINGS="PRINCIPAL_CHAT_ID PRINCIPAL_NAME PRINCIPAL_TG_USERNAME PRINCIPAL_ROLE PRINCIPAL_EMAIL"
fi
# END principal input
# BEGIN optional module maintenance guard
# Novsky can call install-core directly for a secondary instance.
if [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ]; then
  for optional_name in MODULE_CHANNEL_PUBLISH MODULE_INSTAGRAM_DM MODULE_YOUTUBE_COMMENTS; do
    case "${!optional_name:-0}" in
      0|1) ;;
      *) echo "FATAL: $optional_name має некоректне значення у збережених налаштуваннях" >&2; exit 1 ;;
    esac
  done
fi
# END optional module maintenance guard
# The daemon transport is retired. On Claude Code 2.1.208+ the channel plugin no
# longer starts in that mode: the daemon keeps filing incoming updates and nothing
# ever drains them, so the bot answers nobody while sending (crons, alerts) still
# works — which reads as "alive" from every angle. It cost Cash an evening of
# unanswered messages on 2026-07-29, and the watchdog made it worse by restarting
# every four minutes. Refuse the flag instead of honouring it; update.sh removes
# the daemon, its unit and its drop-in from boxes that already have it.
if [ "$MODULE_TRANSPORT_DAEMON" = 1 ]; then
  echo "INFO: транспорт через daemon виведено з експлуатації (у Claude Code 2.1.208+"
  echo "      плагін каналу не запускається, а вхідні повідомлення не читаються)."
  echo "      Залишаю стандартний транспорт; додаткові дії не потрібні."
  MODULE_TRANSPORT_DAEMON=0
fi

export AGENT_NAME OWNER_NAME OWNER_TG_USERNAME OWNER_CHAT_ID ALERT_COPY_CHAT_IDS BOT_USERNAME TIMEZONE CALENDAR_EMAIL DEPLOY_DATE AGENT_USER AGENT_SERVICE

validate_install_kit() {
  local foreign_owner linked_path own_kit
  [ "$(stat -c %U "$KIT")" = root ] || {
    echo "FATAL: комплект розгортання має належати root: $KIT" >&2
    return 1
  }
  foreign_owner="$(find "$KIT" -xdev ! -user root -print -quit)"
  [ -z "$foreign_owner" ] || {
    echo "FATAL: комплект розгортання містить шлях, що не належить root: $foreign_owner" >&2
    return 1
  }
  linked_path="$(find "$KIT" -xdev -type l -print -quit)"
  [ -z "$linked_path" ] || {
    echo "FATAL: комплект розгортання містить символічне посилання: $linked_path" >&2
    return 1
  }
  # One kit folder per agent: the primary runs /opt/claude-tg-starter and every
  # other agent /opt/claude-tg-starter@<user>, so no bot runs a neighbour's kit.
  own_kit=/opt/claude-tg-starter
  [ "$AGENT_USER" = claude ] || own_kit="$own_kit@$AGENT_USER"
  # /opt itself may be a symlink; the kit must be the real folder under it.
  [ "$(cd "$KIT" && pwd -P)" = "$(cd "${own_kit%/*}" && pwd -P)/${own_kit##*/}" ] || {
    echo "FATAL: комплект агента $AGENT_USER має запускатися з $own_kit; оновіть Novsky до останньої версії" >&2
    return 1
  }
}

validate_install_kit

render_template() {
  local source="$1" destination="$2"
  shift 2
  runuser -u "$AGENT_USER" -- env \
    AGENT_NAME="$AGENT_NAME" OWNER_NAME="$OWNER_NAME" \
    OWNER_TG_USERNAME="$OWNER_TG_USERNAME" OWNER_CHAT_ID="$OWNER_CHAT_ID" \
    BOT_USERNAME="$BOT_USERNAME" TIMEZONE="$TIMEZONE" \
    CALENDAR_EMAIL="$CALENDAR_EMAIL" DEPLOY_DATE="$DEPLOY_DATE" OWNER_NOTICE_LOCALE="$OWNER_NOTICE_LOCALE" \
    AGENT_HOME="$H" AGENT_SERVICE="$AGENT_SERVICE" AGENT_USER="$AGENT_USER" \
    python3 "$KIT/assets/lib/render-template.py" "$@" "$source" "$destination"
}
source "$KIT/assets/lib/persona-baseline.sh"

# BEGIN instance persona preflight
# Keep separate hashes for rendered primary personas. A missing hash permits
# only an exact current-template match; a changed template needs proof that
# the installed copy is still the last accepted managed copy.
PERSONA_BASELINE_CLAUDE="$H/.claude/product/CLAUDE.premium.sha256"
PERSONA_BASELINE_PRODUCT="$H/.claude/product/CLAUDE.product.sha256"
PERSONA_EXISTING=0
if [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ] \
    || [ -e "$H/.claude/CLAUDE.premium.md" ] || [ -L "$H/.claude/CLAUDE.premium.md" ] \
    || [ -e "$H/.claude/CLAUDE.product.md" ] || [ -L "$H/.claude/CLAUDE.product.md" ]; then
  PERSONA_EXISTING=1
fi
ROLE_PROFILE="$KIT/assets/product/ROLE.md"
if [ -n "${AGENT_ROLE:-}" ]; then
  ROLE_PROFILE="$KIT/assets/roles/$AGENT_ROLE/ROLE.md"
  [ -f "$ROLE_PROFILE" ] || {
    echo "FATAL: невідома роль агента; оновлення зупинено" >&2
    exit 1
  }
fi
if [ "$PERSONA_EXISTING" = 1 ]; then
  guard_managed_persona check "$KIT/assets/templates/CLAUDE.md.template" \
    "$H/.claude/CLAUDE.premium.md" "$PERSONA_BASELINE_CLAUDE"
  guard_managed_persona check "$ROLE_PROFILE" \
    "$H/.claude/CLAUDE.product.md" "$PERSONA_BASELINE_PRODUCT"
fi
# END instance persona preflight

# BEGIN shared browser helper preflight
# The helper and its state belong to the primary and serve every bot on the
# server. Another bot's update never writes them; it only warns when the host
# copy differs from its own kit's.
warn_shared_browser_helper() {
  [ -d /var/lib/claude-browser/recovery ] \
    && [ ! -L /var/lib/claude-browser/recovery ] \
    && [ -f /usr/local/sbin/claude-browser-recover ] \
    && [ ! -L /usr/local/sbin/claude-browser-recover ] \
    && cmp -s "${KIT}/assets/bin/claude-browser-recover" /usr/local/sbin/claude-browser-recover \
    || echo "WARN: спільний browser helper відрізняється від комплекту агента $AGENT_USER; ним керує основний агент, оновлення триває" >&2
}
if product_has_feature browser; then
  [ ! -L /var/lib/claude-browser/recovery ] || {
    echo "FATAL: каталог стану відновлення браузера не може бути символічним посиланням" >&2
    exit 1
  }
fi
if [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ] && [ "$AGENT_USER" != claude ] \
    && product_has_feature browser; then
  warn_shared_browser_helper
fi
# END shared browser helper preflight

# BEGIN instance system context preflight
SYSTEMD_DIR=/etc/systemd/system
INSTANCE_UNIT_TARGET="$SYSTEMD_DIR/$AGENT_SERVICE"
INSTANCE_LOGROTATE_TARGET="/etc/logrotate.d/cash-$AGENT_USER"
# The template the kit shipped before, byte for byte and never edited: an update may move past it. Only this
# instance's concrete unit is written afterwards; the shared template, its drop-ins and its neighbours stay as they
# are. 7d6b3d80 (22.07.2026) up to OOMPolicy=continue (10.10.2026).
STOCK_INSTANCE_UNIT_SHA256="ba1286760bd4cf6119ec3c00f41a4aaccc68411567535c5599c313e07de434d7"
stock_instance_unit() {
  local sum
  [ -f "$1" ] && [ ! -L "$1" ] || return 1
  cmp -s "$KIT/assets/systemd/claude-telegram@.service" "$1" && return 0
  sum="$(sha256sum "$1" 2>/dev/null)" || return 1
  case " $STOCK_INSTANCE_UNIT_SHA256 " in *" ${sum%% *} "*) return 0 ;; esac
  return 1
}
verify_instance_system_context() {
  [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ] && [ "$AGENT_USER" != claude ] || return 0
  local fragment
  fragment="$(systemctl show "$AGENT_SERVICE" --property=FragmentPath --value --no-pager 2>/dev/null)" || return 1
  case "$fragment" in
    "$SYSTEMD_DIR/claude-telegram@.service"|"$INSTANCE_UNIT_TARGET") ;;
    *) echo "FATAL: служба instance має неочікуване джерело" >&2; return 1 ;;
  esac
  if ! stock_instance_unit "$fragment"; then
    echo "FATAL: unit instance відрізняється від комплекту; потрібне ручне узгодження" >&2
    return 1
  fi
  if [ -e "$INSTANCE_UNIT_TARGET" ] || [ -L "$INSTANCE_UNIT_TARGET" ]; then
    if ! stock_instance_unit "$INSTANCE_UNIT_TARGET"; then
      echo "FATAL: налаштування unit instance змінено; перезапис заборонено" >&2
      return 1
    fi
  fi
  if [ -e "$INSTANCE_LOGROTATE_TARGET" ] || [ -L "$INSTANCE_LOGROTATE_TARGET" ]; then
    if [ ! -f "$INSTANCE_LOGROTATE_TARGET" ] || [ -L "$INSTANCE_LOGROTATE_TARGET" ] \
        || ! sed "s|/home/claude|$H|g" "$KIT/assets/systemd/logrotate-cash" \
             | cmp -s - "$INSTANCE_LOGROTATE_TARGET"; then
      echo "FATAL: налаштування logrotate instance змінено; перезапис заборонено" >&2
      return 1
    fi
  fi
}
verify_instance_system_context
# END instance system context preflight

# Maintenance cannot rewrite the shared root backup context: those paths are
# outside the agent-home rollback. Fail before this installer writes anything.
if [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ]; then
  python3 -B "$KIT/assets/lib/install-backup-context.py" --check-current \
    --allow-maintenance-hold "${legacy_context_args[@]}" --home "$H" --user "$AGENT_USER" \
    --unit "$AGENT_SERVICE" --engine claude >/dev/null || {
      echo "FATAL: backup context needs a reviewed migration before kit maintenance" >&2
      exit 2
    }
fi

# BEGIN agent file reader
# Root reads the agent's channel file for its keys and merges the new one over it. A link the agent put on its path
# would hand root's read of another file to the agent (another agent's keys on a shared server), and the agent's cron
# may run during an update, so no check-then-read holds (Codex, 20.11.2026): each read opens the file from the home's
# descriptor, following no link, and prints it. A missing file reads as empty; anything else refused stops the install.
agent_file() {
  local status=0
  python3 "$KIT/assets/lib/agent-home.py" "$H" "${AGENT_USER:-}" read "$1" || status=$?
  [ "$status" = 0 ] || [ "$status" = 4 ]
}
# END agent file reader
# Check the installed runtime identity before writing templates, credentials or
# cron entries. A wizard may already have replaced the root input agent.env.
if [[ ! "$TELEGRAM_BOT_TOKEN" =~ ^[1-9][0-9]{4,15}:[A-Za-z0-9_-]{20,100}$ ]]; then
  echo "FATAL: перевір формат токена Telegram-бота" >&2
  exit 1
fi
_installed_token="$(agent_file "$H/.claude/channels/telegram/.env" | python3 "$KIT/assets/lib/merge-env.py" --value /dev/stdin TELEGRAM_BOT_TOKEN)"
if [ -n "$_installed_token" ] && [ "${_installed_token%%:*}" != "${TELEGRAM_BOT_TOKEN%%:*}" ]; then
  echo "FATAL: каталог $H належить іншому Telegram-боту; для нового агента задай окремий AGENT_USER" >&2
  exit 1
fi
unset _installed_token
# Verify before package or runtime writes. Only the helper may read a legacy purchase key from root's file.
NOVSKY_LICENSE_KEY="${NOVSKY_LICENSE_KEY:-}"
# The license check is the only process that reads the key from its environment. Nothing else this installer
# starts inherits it: package installs run third-party scripts, and the key is reusable.
export -n NOVSKY_LICENSE_KEY TELEGRAM_BOT_TOKEN BOT_USERNAME OWNER_CHAT_ID
NOVSKY_LICENSE_KEY="$NOVSKY_LICENSE_KEY" python3 "$KIT/assets/lib/claude-license.py" --saved-env "$CONFIG_FILE"
unset NOVSKY_LICENSE_KEY
export TELEGRAM_BOT_TOKEN BOT_USERNAME OWNER_CHAT_ID
# Main's line (until 28.10.2026) keeps four owner settings only in the profile; saved settings do not carry them.
# V2 does not read them yet, and an update must not drop them (Codex, cross-line review 29.10.2026): each keeps the
# profile's own value, an explicit empty value clears it, anything invalid is dropped, as main's installer does.
AGENT_GENDER="${AGENT_GENDER-$(python3 "$KIT/assets/bin/update-safety-check" profile-value --home "$H" AGENT_GENDER 2>/dev/null || true)}"
case "$AGENT_GENDER" in
  ''|male|female) ;;
  *) echo "WARN: AGENT_GENDER має бути male або female; значення не збережено" >&2; AGENT_GENDER= ;;
esac
OWNER_PROGRESS_NOTICES="${OWNER_PROGRESS_NOTICES-$(python3 "$KIT/assets/bin/update-safety-check" profile-value --home "$H" OWNER_PROGRESS_NOTICES 2>/dev/null || true)}"
SECURITY_NOTICE_CHAT="${SECURITY_NOTICE_CHAT-$(python3 "$KIT/assets/bin/update-safety-check" profile-value --home "$H" SECURITY_NOTICE_CHAT 2>/dev/null || true)}"
READ_CONTEXT_BEFORE_ANSWER="${READ_CONTEXT_BEFORE_ANSWER-$(python3 "$KIT/assets/bin/update-safety-check" profile-value --home "$H" --default off READ_CONTEXT_BEFORE_ANSWER 2>/dev/null || true)}"
case "$OWNER_PROGRESS_NOTICES" in
  ''|off|on) ;;
  *) echo "WARN: OWNER_PROGRESS_NOTICES може бути лише on або off; значення не збережено" >&2; OWNER_PROGRESS_NOTICES= ;;
esac
case "$READ_CONTEXT_BEFORE_ANSWER" in
  ''|off|on) ;;
  *) echo "WARN: READ_CONTEXT_BEFORE_ANSWER може бути лише on або off; значення не збережено" >&2; READ_CONTEXT_BEFORE_ANSWER= ;;
esac
if [ -n "$SECURITY_NOTICE_CHAT" ] && ! [[ "$SECURITY_NOTICE_CHAT" =~ ^-[1-9][0-9]{0,19}$ ]]; then
  echo "WARN: SECURITY_NOTICE_CHAT має бути id групи (від'ємне число); значення не збережено" >&2; SECURITY_NOTICE_CHAT=
fi
# The late corporate-module check also guards a restart during installation;
# this early check prevents partial overwrites even for non-corporate kits.
if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet "$AGENT_SERVICE" 2>/dev/null; then
  echo "FATAL: перед зміною ядра зупини $AGENT_SERVICE через maintenance-оновлення (UPGRADING.md)" >&2
  exit 1
fi

# BEGIN Vercel maintenance preflight
# A kit update preserves the owner's installed CLI. Check it before package or
# runtime writes; replacing a missing/broken executable is a separate operation.
verify_preserved_vercel_cli() {
  [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ] || return 0
  local feature_status=0 version cli="$H/.npm-global/bin/vercel"
  if product_has_feature vercel; then
    :
  else
    feature_status=$?
    [ "$feature_status" -eq 1 ] && return 0
    return "$feature_status"
  fi
  [ -x "$cli" ] || {
    echo "FATAL: встановлений Vercel CLI відсутній або не виконується; оновлення комплекту зупинено" >&2
    return 1
  }
  version="$(runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" \
    VERCEL_TELEMETRY_DISABLED=1 NO_UPDATE_NOTIFIER=1 \
    /usr/bin/timeout --foreground 30s "$cli" --version 2>/dev/null)" || {
      echo "FATAL: встановлений Vercel CLI не відповідає; оновлення комплекту зупинено" >&2
      return 1
    }
  [[ "$version" =~ [0-9]+\.[0-9]+\.[0-9]+ ]] || {
    echo "FATAL: версію встановленого Vercel CLI не вдалося перевірити" >&2
    return 1
  }
}
verify_preserved_vercel_cli
# END Vercel maintenance preflight

# BEGIN maintenance dependency preflight
# Maintenance keeps the owner's installed tools. A missing dependency is a
# separate repair, not a reason to fetch a moving package halfway through an
# agent update. Run this before any runtime or configuration writes.
maintenance_require_command() {
  command -v "$1" >/dev/null 2>&1 || {
    echo "FATAL: для оновлення відсутня команда $1; віднови її окремо і повтори" >&2
    return 1
  }
}
maintenance_require_python() {
  local name="$1" import_check="$2" python="$H/.venvs/$1/bin/python"
  [ -x "$python" ] || {
    echo "FATAL: для оновлення відсутнє середовище $name; віднови його окремо і повтори" >&2
    return 1
  }
  runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" "$python" -I -B -c "$import_check" >/dev/null 2>&1 || {
    echo "FATAL: середовище $name не працює; оновлення комплекту зупинено" >&2
    return 1
  }
}
verify_maintenance_dependencies() {
  [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ] || return 0
  maintenance_require_command gh || return 1
  maintenance_require_command sqlite3 || return 1
  "$KIT/assets/lib/install-env" /root /usr/bin/python3 -B -c 'import numpy, markdown' >/dev/null 2>&1 || {
    echo "FATAL: системні Python-залежності пам’яті відсутні; оновлення комплекту зупинено" >&2
    return 1
  }
  if product_has_feature telegram-corporate-sessions; then
    maintenance_require_python heif 'from PIL import Image; from pillow_heif import register_heif_opener' || return 1
    if [ "$MODULE_TELEGRAM_CORPORATE" = 1 ]; then
      maintenance_require_command bwrap || return 1
      maintenance_require_command socat || return 1
    fi
  fi
  if product_has_feature sql-readonly; then
    maintenance_require_python bigquery 'from google.cloud import bigquery' || return 1
  fi
  if product_has_feature finance-data; then
    maintenance_require_python finance 'import yfinance' || return 1
  fi
  if product_has_feature spreadsheets; then
    maintenance_require_python spreadsheets 'import openpyxl, xlsxwriter' || return 1
  fi
  if product_has_feature media-downloads; then
    [ -x "$H/.local/bin/yt-dlp" ] && [ -x "$H/.local/bin/deno" ] || {
      echo "FATAL: yt-dlp або Deno відсутній; оновлення комплекту зупинено" >&2
      return 1
    }
  fi
  if product_has_feature video-edit; then
    AGENT_USER="$AGENT_USER" CLAUDE_UPDATE_MAINTENANCE=1 \
      bash "$KIT/scripts/install-video-edit.sh" --preflight-maintenance || return 1
  fi
}
verify_maintenance_dependencies
# END maintenance dependency preflight

# BEGIN external side-effect maintenance preflight
# The retired Graphify extension may contain owner data, and a missing gog
# would make the installer download into /usr/local/bin. Neither action belongs
# to a kit update. Decide before package, runtime, or configuration writes.
if [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ]; then
  if [ -e /opt/claude-graphify ] || [ -L /opt/claude-graphify ]; then
    echo "FATAL: Graphify вже встановлено; перевір його дані окремо перед оновленням комплекту" >&2
    exit 1
  fi
  if product_has_feature google-workspace && ! command -v gog >/dev/null 2>&1 && [ ! -x "$H/.local/lib/novsky-gog/gog" ]; then
    echo "FATAL: gog відсутній; віднови Google CLI окремо перед оновленням комплекту" >&2
    exit 1
  fi
fi
# END external side-effect maintenance preflight

# BEGIN Starter foundation preflight
STARTER_FOUNDATION_REQUIRED=0
validate_starter_foundation() {
  local product_id
  product_id="$(python3 "$PRODUCT_CONFIG" get productId)" || return 2
  [ "$product_id" = starter ] || return 0
  # A completed existing agent keeps its deliberate feature settings. Retrying
  # an interrupted first install must still pass the new-agent foundation.
  if [ ! -e "$H/.claude/product/starter-foundation-pending" ] && {
    [ -e "$H/.claude/product/runtime.json" ] ||
    [ -e "$H/.claude/channels/telegram/.env" ] || [ -e "$H/CLAUDE.md" ];
  }; then
    return 0
  fi
  if [ -z "${OPENAI_API_KEY//[[:space:]]/}" ]; then
    echo "FATAL: Novsky Starter потребує OpenAI API key для голосових і векторної пам’яті. Додай ключ у Novsky та повтори встановлення." >&2
    return 1
  fi
  if [ "$MEMORY_EMBEDDINGS_OPENAI" != enabled ]; then
    echo "FATAL: Novsky Starter потребує ввімкненої векторної пам’яті. Підтвердь її налаштування в Novsky (MEMORY_EMBEDDINGS_OPENAI=enabled)." >&2
    return 1
  fi
  STARTER_FOUNDATION_REQUIRED=1
}
# END Starter foundation preflight
validate_starter_foundation

# BEGIN saved input preflight
# Novsky runs this installer itself for a second agent, without update.sh's preflight, so a saved value it refuses
# further down must be refused here, before the first write (Арти, 03.11.2026: a refusal after the writes left the
# update in recovery-hold with the bot stopped). Same reading as below, nothing written: the channel file must parse,
# and the memory and delivery values this run would take from it must be ones this installer accepts.
# The channel file read once through agent_file (no link followed); a missing one reads as empty.
_preflight_channel="$(mktemp)"
agent_file "$H/.claude/channels/telegram/.env" >"$_preflight_channel" || { rm -f "$_preflight_channel"; exit 1; }
if [ -s "$_preflight_channel" ]; then
  _preflight_empty="$(mktemp)"
  _preflight_out="$(mktemp)"
  if ! python3 "$KIT/assets/lib/merge-env.py" "$_preflight_channel" "$_preflight_empty" "$_preflight_out" >/dev/null 2>&1; then
    rm -f "$_preflight_empty" "$_preflight_out"
    rm -f "$_preflight_channel"
    echo "FATAL: наявний файл середовища каналу містить небезпечні присвоєння" >&2
    exit 1
  fi
  rm -f "$_preflight_empty" "$_preflight_out"
fi
_preflight_memory="$MEMORY_EMBEDDINGS_OPENAI"
if [ -z "$MEMORY_EMBEDDINGS_OPENAI_INPUT" ] && [ -r "$_preflight_channel" ]; then
  _preflight_value="$(python3 "$KIT/assets/lib/merge-env.py" --value "$_preflight_channel" MEMORY_EMBEDDINGS_OPENAI)"
  [ -z "$_preflight_value" ] || _preflight_memory="$_preflight_value"
fi
case "$_preflight_memory" in
  enabled|disabled) ;;
  *)
    rm -f "$_preflight_channel"
    echo "FATAL: MEMORY_EMBEDDINGS_OPENAI містить недопустиме значення" >&2
    exit 2
    ;;
esac
_preflight_authority="$TG_DELIVERY_AUTHORITY"
if [ -z "$TG_DELIVERY_AUTHORITY_INPUT" ] && [ "$NEW_AGENT" = 1 ]; then
  _preflight_authority=receiver
elif [ -z "$TG_DELIVERY_AUTHORITY_INPUT" ] && [ -r "$_preflight_channel" ]; then
  _preflight_value="$(python3 "$KIT/assets/lib/merge-env.py" --value "$_preflight_channel" TG_DELIVERY_AUTHORITY)"
  [ -z "$_preflight_value" ] || _preflight_authority="$_preflight_value"
fi
case "$_preflight_authority" in
  guard|shadow|receiver) ;;
  *)
    rm -f "$_preflight_channel"
    echo "FATAL: TG_DELIVERY_AUTHORITY містить недопустиме значення «${_preflight_authority}» (очікується guard, shadow або receiver)" >&2
    exit 2
    ;;
esac
rm -f "$_preflight_channel"
unset _preflight_channel _preflight_memory _preflight_authority _preflight_value _preflight_empty _preflight_out
# END saved input preflight

# Declared document tools work in personal and isolated company workspaces.
# This exports only root-managed package configuration, never an agent's venv.
python3 "$KIT/assets/lib/install-artifact-tools.py" --install \
  --plugins-file "$KIT/assets/product/managed-plugins.json"

# The stuck-turn watchdog queries the message log through the sqlite3 CLI and is
# silently inert without it. onboard.sh installs no system packages, so a bare
# check would dead-end a customer install; take the package ourselves (we are
# root here) and only fail when it is still unavailable afterwards.
if ! command -v gh >/dev/null 2>&1; then
  if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
    "$KIT/assets/lib/install-env" /root DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=120 update -qq
    "$KIT/assets/lib/install-env" /root DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=120 install -y -q gh
  fi
fi

if ! command -v sqlite3 >/dev/null 2>&1; then
  if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
    "$KIT/assets/lib/install-env" /root DEBIAN_FRONTEND=noninteractive apt-get install -y -q sqlite3 >/dev/null 2>&1 || true
  fi
  command -v sqlite3 >/dev/null 2>&1 || {
    echo "FATAL: sqlite3 відсутній, і його не вдалося встановити; виконай apt-get install -y sqlite3" >&2
    exit 1
  }
fi

# Native corporate sessions use Claude Code's OS sandbox. Provision ordinary
# runtime packages for those kits only; host security policy is not changed here.
if product_has_feature telegram-corporate-sessions && [ "$MODULE_TELEGRAM_CORPORATE" = 1 ]; then
  if ! command -v bwrap >/dev/null 2>&1 || ! command -v socat >/dev/null 2>&1; then
    if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
      "$KIT/assets/lib/install-env" /root DEBIAN_FRONTEND=noninteractive apt-get install -y -q bubblewrap socat >/dev/null 2>&1 || true
    fi
  fi
  for dependency in bwrap socat; do
    command -v "$dependency" >/dev/null 2>&1 || {
      echo "FATAL: bubblewrap/socat відсутні, і їх не вдалося встановити; виконай apt-get install -y bubblewrap socat" >&2
      exit 1
    }
  done
  # The module installer repeats this probe, but by then ~/bin and the crontab
  # are already rewritten (18.09.2026). Prove the host policy while nothing has
  # been touched. On a first install the agent user does not exist yet; the
  # installer's own probe still guards the module swap there.
  if id "$AGENT_USER" >/dev/null 2>&1 \
    && ! runuser -u "$AGENT_USER" -- env HOME="$H" bwrap --unshare-user --unshare-pid --unshare-net \
      --ro-bind / / --proc /proc --dev /dev -- /usr/bin/true >/dev/null 2>&1; then
    echo "FATAL: перевірка Linux user namespaces для $AGENT_USER не пройшла — корпоративний модуль не встановиться. Адміністратор має погодити профіль modules/telegram-corporate/native-bwrap.apparmor для /usr/bin/bwrap (UPGRADING.md); не вимикай захист хоста. Інсталяцію не змінено." >&2
    exit 1
  fi
fi

# Semantic memory runs from the system Python. install-base provisions numpy on
# guided clean installs; this convergence path also covers direct product
# installs and upgrades from releases that predate vector search.
if ! "$KIT/assets/lib/install-env" /root /usr/bin/python3 -c 'import numpy' >/dev/null 2>&1; then
  if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
    "$KIT/assets/lib/install-env" /root DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3-numpy >/dev/null 2>&1 || true
  fi
fi
"$KIT/assets/lib/install-env" /root /usr/bin/python3 -c 'import numpy' >/dev/null 2>&1 || {
  echo "FATAL: python3-numpy відсутній, і його не вдалося встановити" >&2
  exit 1
}

# Веб-звіт рендерить нотатки вольта в HTML. Системний Python на 24.04 зовнішньо
# керований, тому пакет ставимо тут, а не pip-ом під час першого запуску.
if ! "$KIT/assets/lib/install-env" /root /usr/bin/python3 -c 'import markdown' >/dev/null 2>&1; then
  if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
    "$KIT/assets/lib/install-env" /root DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3-markdown >/dev/null 2>&1 || true
  fi
fi
"$KIT/assets/lib/install-env" /root /usr/bin/python3 -c 'import markdown' >/dev/null 2>&1 || {
  echo "FATAL: python3-markdown відсутній, і його не вдалося встановити" >&2
  exit 1
}

write_shell_value() {
  local file="$1" name="$2" value quoted rest out=
  value="${!name-}"
  printf -v quoted '%q' "$value"
  # An update runs this under `env -i`, where %q writes non-ASCII as $'\320…' (Cash, 29.10.2026): that form alone
  # becomes POSIX single quotes, which keep the bytes; every other value stays as %q wrote it (raw readers expect
  # `0`, `Europe/Lisbon`). Every line boundary Python's splitlines() knows keeps %q, which the readers now decode:
  # inside quotes it would split their line.
  case "$value" in
    *[$'\n\r\v\f\x1c\x1d\x1e']*|*$'\xc2\x85'*|*$'\xe2\x80\xa8'*|*$'\xe2\x80\xa9'*)
      printf '%s=%s\n' "$name" "$quoted" >> "$file"; return ;;
  esac
  if [[ $quoted != \$\'* ]]; then
    printf '%s=%s\n' "$name" "$quoted" >> "$file"
    return
  fi
  rest=$value
  while [[ $rest == *\'* ]]; do
    out+=${rest%%\'*}\'\\\'\'
    rest=${rest#*\'}
  done
  printf "%s='%s'\n" "$name" "$out$rest" >> "$file"
}

read_channel_value() {
  local file="$1" name="$2"
  # agent_file reads a missing file as empty and refuses a link, a dangling one too.
  agent_file "$file" | python3 "$KIT/assets/lib/merge-env.py" --value /dev/stdin "$name"
}
# A file of the agent's an older kit left root's own is handed back before the agent rewrites it; a link is the agent's
# own business and is left to the agent's rights.
agent_owns() {
  [ -L "$1" ] || [ ! -e "$1" ] || "${AGENT_HOME_WRITE[@]}" own - "$1"
}

copy_tree_no_clobber() {
  local source="$1" destination="$2"
  if cp --help 2>&1 | grep -q -- '--update='; then
    runuser -u "$AGENT_USER" -- cp -r --no-preserve=ownership --preserve=mode,timestamps \
      --update=none "$source/." "$destination/"
  else
    runuser -u "$AGENT_USER" -- cp -rn --no-preserve=ownership "$source/." "$destination/"
  fi
}


# BEGIN limit recovery initialization helpers
# Absorb a short scheduler-boundary overlap, but never let installation advance
# to the managed cron block unless initialize returns canonical success.
LIMIT_RECOVERY_INITIALIZE_ATTEMPTS=5
LIMIT_RECOVERY_INITIALIZE_RETRY_SECONDS=1

initialize_limit_recovery_mode() {
  local mode="$1" attempt status=75
  for ((attempt = 1; attempt <= LIMIT_RECOVERY_INITIALIZE_ATTEMPTS; attempt++)); do
    status=0
    runuser -u "$AGENT_USER" -- env \
      HOME="$H" CLAUDE_TELEGRAM_SERVICE="$AGENT_SERVICE" \
      TG_DROP_PENDING_ON_BOOT="$TG_DROP_PENDING_ON_BOOT" \
      "$H/bin/claude-limit-recovery" "$mode" || status=$?
    if [ "$status" -eq 0 ]; then
      return 0
    fi
    if [ "$status" -ne 75 ]; then
      echo "FATAL: не вдалося ініціалізувати відновлення після ліміту Claude (статус $status)" >&2
      return "$status"
    fi
    if [ "$attempt" -lt "$LIMIT_RECOVERY_INITIALIZE_ATTEMPTS" ]; then
      sleep "$LIMIT_RECOVERY_INITIALIZE_RETRY_SECONDS"
    fi
  done
  echo "FATAL: блокування ініціалізації відновлення після ліміту Claude залишилося зайнятим" >&2
  return 1
}

initialize_limit_recovery_state() {
  initialize_limit_recovery_mode --initialize || return $?
  initialize_limit_recovery_mode --initialize-notices
}
# END limit recovery initialization helpers

echo "[1/7] користувач і каталоги"
id "$AGENT_USER" >/dev/null 2>&1 || useradd -m -s /bin/bash "$AGENT_USER"
# BEGIN Nooman local models
# The Wizard requests this only for a new Premium profile. A registered
# profile keeps the same provider on maintenance, including a retry.
NOOMAN_LOCAL=0
local_profile="/etc/nooman-models/$(id -u "$AGENT_USER").local"
if [ "$(python3 "$PRODUCT_CONFIG" get productId)" = premium ] && {
    { [ "$NEW_AGENT" = 0 ] && [ -f "$H/.claude/nooman-models" ] && [ -f "$local_profile" ] && grep -qxF "$AGENT_USER" "$local_profile"; } ||
    { [ "${NOOMAN_LOCAL_MODELS:-0}" = 1 ] && [ -z "$OPENAI_API_KEY" ]; }; }; then
  echo "Налаштовуємо голосові повідомлення та пам’ять"
  env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root DEBIAN_FRONTEND=noninteractive \
    /bin/bash "$KIT/assets/local-models/install.sh" "$AGENT_USER" || {
      echo "FATAL: не вдалося підготувати голос і пам’ять. Перевір з’єднання та місце на сервері, повтори встановлення." >&2
      exit 1
    }
  NOOMAN_LOCAL=1
  VOICE_SETUP_STATUS=configured
fi
# END Nooman local models
# BEGIN retired private browser guard
# Kits of 24-26.10 left an nft guard that rejects this agent on the shared browser port; the private browser it served is
# gone, so without this the agent never reaches the shared browser again (Clone, 20.11.2026).
python3 "$KIT/assets/lib/retire-private-browser-guard.py" "$AGENT_USER" "$AGENT_SERVICE"
# END retired private browser guard
# Root's directories and copies in the agent's home follow no link the agent planted (Codex, 20.11.2026).
AGENT_HOME_WRITE=(python3 "$KIT/assets/lib/agent-home.py" "$H" "$AGENT_USER")
"${AGENT_HOME_WRITE[@]}" dir 755 "$H/bin" "$H/obsidian-vault" \
  "$H/.claude" "$H/.claude/skills" "$H/.claude/agents" \
  "$H/.claude/channels/telegram" "$H/.claude/product"
"${AGENT_HOME_WRITE[@]}" dir 700 \
  "$H/logs" "$H/.claude/memory" "$H/.claude/goals" "$H/.claude/projects" "$H/backups" \
  "$H/telegram-outbox" \
  "$H/.cache" "$H/.cache/codex-image" "$H/.cache/codex-image/prompts" \
  "$H/.cache/video-edit" \
  "$H/obsidian-vault/learning/pending" "$H/obsidian-vault/learning/history"
if [ "$NOOMAN_LOCAL" = 1 ]; then
  "${AGENT_HOME_WRITE[@]}" copy 600 "$local_profile" "$H/.claude/nooman-models"
fi
# BEGIN installer record
# A first install that names one more administrator names its installer: Novsky passes there the person who sets the
# agent up. Only he, from his own private chat, leaves the agent notes about its owner for the owner's chat
# (agent-rules, scope brief). An update never writes this record, so who may change a running agent stays as it is
# until its owner names the person (agent-rules installer).
if [ "$NEW_AGENT" = 1 ] && [[ "$ADDITIONAL_ADMIN_CHAT_IDS" =~ ^[1-9][0-9]{0,19}$ ]] \
  && [ "$ADDITIONAL_ADMIN_CHAT_IDS" != "$OWNER_CHAT_ID" ]; then
  runuser -u "$AGENT_USER" -- sh -c 'umask 077 && printf "{\"id\": \"%s\", \"at\": \"%s\", \"source\": \"install\"}\n" "$2" "$3" > "$1"' \
    sh "$H/.claude/channels/telegram/installer.json" "$ADDITIONAL_ADMIN_CHAT_IDS" "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
fi
# END installer record
install -d -m 700 "$CONFIG_DIR"
# An agent on the live engines reads root's marker in this folder as its own user. An update that left the folder
# at 700 started it in the interactive session instead of its live engine, with no alarm (Cash, 11.10 and 10.11.2026).
[ ! -e "$CONFIG_DIR/live-engines-allowed" ] || chmod 755 "$CONFIG_DIR"
# A first install that stops on the way is no new agent when it runs again (its runtime.json, its CLAUDE.md), yet its
# modules were never set up: this mark, gone once the product modules preinstall has run, keeps that repeat a first one.
MODULES_PENDING="$CONFIG_DIR/modules-preinstall-$AGENT_USER.pending"
[ "$NEW_AGENT" != 1 ] || : > "$MODULES_PENDING"
if [ "$PERSONA_EXISTING" = 1 ]; then
  # Preflight proved both files before the first managed runtime write. Seed
  # hashes only from an exact former kit render, then let the normal guard
  # reconcile them with the candidate template.
  guard_managed_persona seed "$KIT/assets/templates/CLAUDE.md.template" \
    "$H/.claude/CLAUDE.premium.md" "$PERSONA_BASELINE_CLAUDE"
  guard_managed_persona seed "$ROLE_PROFILE" \
    "$H/.claude/CLAUDE.product.md" "$PERSONA_BASELINE_PRODUCT"
fi
if [ "$STARTER_FOUNDATION_REQUIRED" = 1 ]; then
  install -m 600 /dev/null "$H/.claude/product/starter-foundation-pending"
fi

# Every package install/import uses install-env: public settings only, including future secret names.

# Agent runtimes, installed into the account's OWN prefix. bun must resolve from
# $H/.local/bin: Claude spawns MCP servers with a trimmed PATH that excludes
# /usr/local/bin, and a bun that lives only there fails to launch the Telegram
# poller with no useful error. Both installs are idempotent.
if [ ! -x "$H/.local/bin/bun" ]; then
  echo "  встановлюю середовище виконання bun"
  runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" \
    npm install -g --prefix "$H/.local" bun >/dev/null
fi
# A pre-provisioned account may still have the CLI from an older image.
# Only a new agent taking the default model needs this version check.
install_claude=0
if [ ! -x "$H/.local/bin/claude" ]; then
  install_claude=1
elif [ "$NEW_AGENT" = 1 ] && [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ] && [ ! -e "$H/.claude/settings.json" ]; then
  installed_cli=$(runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" \
    "$H/.local/bin/claude" --version | awk 'NR == 1 {print $1}') || installed_cli=""
  if [[ ! "$installed_cli" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || dpkg --compare-versions "$installed_cli" lt 2.1.354; then
    install_claude=1
  fi
fi
if [ "$install_claude" = 1 ]; then
  echo "  встановлюю Claude Code CLI"
  runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" \
    npm install -g --prefix "$H/.local" @anthropic-ai/claude-code >/dev/null
fi
# The --prefix flag above applies to that one command and is never written to
# config, so `npm config get prefix` stayed at the system default the agent user
# cannot write to. Claude Code's self-updater targets that prefix, so every
# attempt failed and installs froze on whatever version shipped that day — one
# customer sat 11 releases behind for 19 days and only saw it as a UI warning.
if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
  runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" npm config set prefix "$H/.local" >/dev/null
fi

for runtime in bun claude; do
  [ -x "$H/.local/bin/$runtime" ] || {
    echo "FATAL: $runtime не встановлено в $H/.local/bin" >&2
    exit 1
  }
done

echo "[2/7] керовані ресурси; дані власника зберігаються"
runuser -u "$AGENT_USER" -- env HOME="$H" \
  python3 "$KIT/assets/bin/update-safety-check" apply \
  --home "$H" \
  --kit "$KIT" \
  --policy "$KIT/assets/product/managed-runtime.json" \
  --baseline "$H/.claude/product/managed-runtime-baseline.json" \
  --owner "$AGENT_USER" \
  --defer-baseline
# BEGIN browser helper install
if product_has_feature browser; then
  # Only the primary writes the shared helper; another bot keeps its sudoers line.
  if [ "$AGENT_USER" = claude ]; then
    install -d -m 700 -o root -g root /var/lib/claude-browser/recovery
    install -m 755 -o root -g root "${KIT}/assets/bin/claude-browser-recover" /usr/local/sbin/claude-browser-recover
  fi
fi
# END browser helper install
# The applicators of managed files, the one above too, run with the agent's own rights: where root went by a name in
# the agent's folders, a name swapped for a link sent root's write, mode or ownership elsewhere (security review,
# 26.11.2026). What an interrupted run or an operator left in their folders as root would be unreadable or unreplaceable
# to them, so root hands those folders over first, each step opened from its parent and no link followed. Only here,
# once the first managed files are written: before that a failed update is rolled back by Novsky, whose rollback takes
# an owner changed in these folders for a change it cannot explain and leaves the bot stopped.
"${AGENT_HOME_WRITE[@]}" adopt "$H/.claude/product" "$H/.claude/skills" "$H/.claude/skills.disabled" "$H/.claude/agents"
runuser -u "$AGENT_USER" -- env HOME="$H" \
  python3 "$KIT/assets/lib/reconcile-managed-runtime.py" \
  "$H" "$KIT/assets/product/managed-runtime.json" \
  "$H/.claude/product/managed-runtime.json"
# Removed helpers without a verified baseline may contain owner changes.
# reconcile-managed-runtime handles proven managed retirements; do not delete
# unclassified paths after the update plan has preserved them (main d71c3f84).
# ~/bin/owner-send, wa-chat and wa-media follow the kit on every update, by their module's own rule: only while each holds
# the bytes the module setup recorded or an earlier kit's (modules/personal-inbox/known-sha256.json); one the bot changed
# stays and is named, the others are still refreshed.
# 01.11.2026, Brodsky and ST: a move from main's line retired bin/owner_approval.py, which main's owner-send loaded at
# start. 23.11.2026, Brodsky: his kit of 19.11 sent WhatsApp files, his owner-send of 10.10 knew no --file, and the agent
# told the owner «файлом нельзя, модуль шлёт только текст». The current owner-send works beside an older bridge and names
# the setup that teaches that bridge files; the bridge and the other helpers come only with that setup. Not for a product
# without the module (a role kit carries no modules/personal-inbox), and not for a setup older than wa-bridge-run (10.10):
# its bridge log has no run lines, so the current owner-send would read its archive as never settled.
if product_has_feature personal-inbox \
  && [ -x "$H/bin/wa-bridge-run" ] && [ -s "$H/.claude/product/modules/personal-inbox.files.json" ]; then
  owner_send_stage="$(mktemp -d)"
  install -d -m 755 "$owner_send_stage/bin"
  # wa-chat and wa-media too (Codex, 03.12.2026): a number finds a person kept under his hidden …@lid only with the
  # current readers; the bridge still comes only with the module's setup.
  for helper in owner-send wa-chat wa-media; do
    if [ "$helper" = owner-send ] && { [ ! -f "$H/bin/$helper" ] || [ -L "$H/bin/$helper" ]; }; then
      continue  # preserve an absent or linked sender; the readers still receive their updates
    fi
    install -m 755 "$KIT/modules/personal-inbox/bin/$helper" "$owner_send_stage/bin/$helper"
  done
  chown -R "$AGENT_USER:$AGENT_USER" "$owner_send_stage"
  runuser -u "$AGENT_USER" -- env HOME="$H" python3 "$KIT/assets/lib/module-setup.py" refresh personal-inbox \
    "$owner_send_stage" || echo "  ⚠ помічники особистої скриньки, які змінив власник, лишилися як були (див. вище)" >&2
  rm -rf "$owner_send_stage"
fi

# Retire the removed optional graph-memory extension from existing installs.
# A maintenance update must never purge an existing owner's graph data;
# keep this compatibility tombstone on fresh installs only.
if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
  if [ -x /opt/claude-graphify/bin/graphify ]; then
    (
      cd "$H/obsidian-vault"
      runuser -u "$AGENT_USER" -- env HOME="$H" \
        /opt/claude-graphify/bin/graphify uninstall --platform claude --purge
    ) >/dev/null 2>&1 || true
  fi
  rm -rf "$H/bin/graphify-vault" \
    "$H/.claude/skills/graphify" \
    "$H/obsidian-vault/graphify-out"
  # The extension itself is shared by the server; only the primary removes it.
  [ "$AGENT_USER" != claude ] || rm -rf /opt/claude-graphify
  agent_owns "$H/.claude/CLAUDE.md"
  runuser -u "$AGENT_USER" -- python3 "$KIT/assets/lib/remove-markdown-section.py" \
    "$H/.claude/CLAUDE.md" "## graphify"
fi

"${AGENT_HOME_WRITE[@]}" copy 644 "$KIT/assets/telegram-server-fixed.ts" "$H/telegram-server-fixed.ts"
"${AGENT_HOME_WRITE[@]}" copy 600 \
  "$KIT/assets/product/telegram-plugin-compat.json" \
  "$H/.claude/product/telegram-plugin-compat.json"
# BEGIN selected agent systemd unit
# A concrete instance unit keeps a targeted install from changing the shared
# template used by every other secondary agent on this host.
verify_instance_system_context
if [ "$AGENT_USER" = claude ]; then
  install -m 644 "$KIT/assets/systemd/claude-telegram.service" "/etc/systemd/system/$AGENT_SERVICE"
else
  install -m 644 "$KIT/assets/systemd/claude-telegram@.service" "/etc/systemd/system/$AGENT_SERVICE"
fi
# END selected agent systemd unit
systemctl daemon-reload 2>/dev/null || true
# BEGIN shared browser context
# The browser's own installer runs at the first install: an update leaves the browser service as an earlier kit set it
# up. Here a unit exactly as the earlier kits installed it becomes this kit's unit, which starts the server with
# --shared-browser-context; without the flag only one session of the agent can use the browser at a time, and its
# scheduled tasks are refused with «Browser is already in use» (Volchenko, 18.11.2026). The server has been the one
# pinned version since the kit has a browser, so it knows the flag. A unit somebody changed and a drop-in that
# replaces the start command stay as they are and are said aloud. Only the primary writes the shared service, the
# service is never created or started here, and nothing here stops the update.
browser_unit=/etc/systemd/system/claude-browser.service
if product_has_feature browser && [ "$AGENT_USER" = claude ] && [ -f "$browser_unit" ] && [ ! -L "$browser_unit" ]; then
  if sed 's/ --shared-browser-context//' "$KIT/assets/systemd/claude-browser.service" 2>/dev/null | cmp -s - "$browser_unit"; then
    if install -m 644 "$KIT/assets/systemd/claude-browser.service" "$browser_unit.new" \
        && mv -f "$browser_unit.new" "$browser_unit" && systemctl daemon-reload; then
      echo "  браузер: служба має команду запуску цього кита"
    else
      echo "WARN: службу браузера не вдалося оновити до команди запуску цього кита" >&2
    fi
  fi
  # Kits of 19-29.10 wrote claude-browser.service.d/30-hardening.conf with MemoryHigh=1536M and MemoryMax=2G for the
  # browser of one session; later kits dropped those limits but left the file on installed servers. One browser serves
  # every session since 19.11, and at that cap it stalls on memory most of the time (Арти, 25.11.2026: 90% of its time
  # stalled, Chromium re-reading its files from disk, load 27 on 4 CPUs). Exactly those two lines of the kit's own
  # drop-in go (the network block and the other limits stay); the reload sets the running browser's cgroup without the
  # cap, so its tabs stay. cash-healthcheck watches its memory instead. Other values and a drop-in somebody else wrote
  # stay as they are.
  browser_cap="$browser_unit.d/30-hardening.conf"
  if [ -f "$browser_cap" ] && [ ! -L "$browser_cap" ] && grep -q '^# Kit drop-in for claude-browser.service' "$browser_cap" \
      && grep -q -x -E 'MemoryHigh=1536M|MemoryMax=2G' "$browser_cap"; then
    if grep -v -x -E 'MemoryHigh=1536M|MemoryMax=2G' "$browser_cap" > "$browser_cap.new" && chmod 644 "$browser_cap.new" \
        && mv -f "$browser_cap.new" "$browser_cap"; then
      if systemctl daemon-reload; then
        echo "  браузер: знято межу пам'яті 2 ГБ від старого кита"
      else
        echo "WARN: межу пам'яті браузера знято у файлі; вона зникне після наступного перезавантаження systemd" >&2
      fi
    else
      rm -f "$browser_cap.new" 2>/dev/null || true
      echo "WARN: межу пам'яті браузера від старого кита не вдалося зняти" >&2
    fi
  fi
  # What systemd has loaded decides: a server still running without the flag takes it at a restart. One that does
  # not come back is the health check's to repair and report.
  case "$(systemctl show claude-browser.service -p ExecStart --value 2>/dev/null || true)" in
    '') ;;
    *' --shared-browser-context '*)
      if ps -ww -u claude-browser -o args= 2>/dev/null \
          | awk '/(^| )[^ ]*\/playwright-mcp( |$)/ && !/ --shared-browser-context( |$)/ { old = 1 } END { exit !old }'; then
        systemctl try-restart claude-browser.service 2>/dev/null \
          || echo "WARN: службу браузера не вдалося перезапустити з --shared-browser-context" >&2
      fi ;;
    *) echo "WARN: служба браузера запускається без --shared-browser-context: сесії агента користуються браузером по черзі" >&2 ;;
  esac
fi
# END shared browser context
sed "s|/home/claude|$H|g" "$KIT/assets/systemd/logrotate-cash" > "/etc/logrotate.d/cash-$AGENT_USER"
chmod 644 "/etc/logrotate.d/cash-$AGENT_USER"
# BEGIN managed skill installation
# Render the candidate before comparing it to the installed checksum. Copying
# or rendering again below would bypass owner-edit preservation.
runuser -u "$AGENT_USER" -- env HOME="$H" \
  AGENT_NAME="$AGENT_NAME" OWNER_NAME="$OWNER_NAME" \
  OWNER_TG_USERNAME="$OWNER_TG_USERNAME" OWNER_CHAT_ID="$OWNER_CHAT_ID" \
  BOT_USERNAME="$BOT_USERNAME" TIMEZONE="$TIMEZONE" \
  CALENDAR_EMAIL="$CALENDAR_EMAIL" DEPLOY_DATE="$DEPLOY_DATE" \
  AGENT_HOME="$H" AGENT_SERVICE="$AGENT_SERVICE" AGENT_USER="$AGENT_USER" \
  python3 "$KIT/assets/lib/reconcile-managed-skills.py" \
  "$H/.claude/skills" "$KIT/assets/product/managed-skills.json" \
  "$H/.claude/product/managed-skills.json" \
  --source "$KIT/assets/skills" \
  --external-source "$KIT/assets/external-skills" \
  --baseline "$H/.claude/product/managed-skills-baseline.json"
# END managed skill installation
"${AGENT_HOME_WRITE[@]}" copy 600 \
  "$KIT/assets/product/runtime.json" "$H/.claude/product/runtime.json"
notice_product="$(python3 "$PRODUCT_CONFIG" get productId)"
case "$notice_product" in
  premium|premium-individual)
    "${AGENT_HOME_WRITE[@]}" copy 644 "$KIT/COPYRIGHT.md" "$H/.claude/product/COPYRIGHT.md"
    ;;
esac
"${AGENT_HOME_WRITE[@]}" copy 600 \
  "$KIT/assets/product/managed-plugins.json" \
  "$H/.claude/product/managed-plugins.json"
"${AGENT_HOME_WRITE[@]}" copy 600 \
  "$KIT/assets/product/plugin-contract.json" \
  "$H/.claude/product/plugin-contract.json"
# The same checksum applicator protects base and role subagents. It installs
# selected role files directly, without copying/deleting the raw role folder.
runuser -u "$AGENT_USER" -- env HOME="$H" \
  bash "$KIT/assets/lib/activate-role-subagents.sh" "$KIT" "$H" "$AGENT_USER" "${ACTIVE_ROLES:-}"

if product_has_feature telegram-corporate-sessions; then
  if [ ! -x "$H/.venvs/heif/bin/python" ]; then
    if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
      runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" python3 -m venv "$H/.venvs/heif" || {
        echo "FATAL: для HEIF-конвертера потрібен python3-venv" >&2
        exit 1
      }
    fi
  fi
  if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
    runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" "$H/.venvs/heif/bin/python" -m pip \
      install -q --requirement "$KIT/assets/requirements/heif.txt"
  fi
  runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" "$H/.venvs/heif/bin/python" -I \
    -c 'from PIL import Image; from pillow_heif import register_heif_opener; register_heif_opener(thumbnails=False)'
fi

if product_has_feature sql-readonly; then
  if [ ! -x "$H/.venvs/bigquery/bin/python" ]; then
    if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
      runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" python3 -m venv "$H/.venvs/bigquery" || {
        echo "FATAL: для sql-readonly потрібен python3-venv" >&2
        exit 1
      }
    fi
  fi
  if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
    runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" "$H/.venvs/bigquery/bin/python" -m pip \
      install -q --requirement "$KIT/assets/requirements/bigquery.txt"
  fi
  runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" "$H/.venvs/bigquery/bin/python" \
    -c 'from google.cloud import bigquery'
fi

if product_has_feature finance-data; then
  if [ ! -x "$H/.venvs/finance/bin/python" ]; then
    if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
      runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" python3 -m venv --system-site-packages "$H/.venvs/finance" || {
        echo "FATAL: для finance-data потрібен python3-venv" >&2
        exit 1
      }
    fi
  fi
  if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
    runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" "$H/.venvs/finance/bin/pip" install -q --upgrade yfinance
  fi
  runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" "$H/.venvs/finance/bin/python" -c 'import yfinance'
fi

if product_has_feature spreadsheets; then
  if [ ! -x "$H/.venvs/spreadsheets/bin/python" ]; then
    if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
      runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" python3 -m venv --system-site-packages \
        "$H/.venvs/spreadsheets" || {
          echo "FATAL: для spreadsheets потрібен python3-venv" >&2
          exit 1
        }
    fi
  fi
  if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
    runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" "$H/.venvs/spreadsheets/bin/pip" \
      install -q --upgrade openpyxl xlsxwriter
  fi
  runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" "$H/.venvs/spreadsheets/bin/python" \
    -c 'import openpyxl, xlsxwriter'
fi

SETTINGS_FILE="$H/.claude/settings.json"
if [ ! -e "$SETTINGS_FILE" ]; then
  render_template "$KIT/assets/templates/settings.json" "$SETTINGS_FILE"
fi
# The agent's own file, rewritten as the agent: a link there leads only where the agent may write (Codex, 20.11.2026).
agent_owns "$SETTINGS_FILE"
runuser -u "$AGENT_USER" -- python3 "$KIT/assets/lib/migrate-settings.py" \
  "$SETTINGS_FILE" "$KIT/assets/templates/settings.json" \
  "$KIT/assets/product/managed-plugins.json"

for memory_file in MEMORY.md USER.md; do
  if [ ! -e "$H/.claude/memory/$memory_file" ]; then
    "${AGENT_HOME_WRITE[@]}" copy 600 \
      "$KIT/assets/templates/$memory_file" "$H/.claude/memory/$memory_file"
  fi
done
# BEGIN memory map template
# Memory v2 (owner, 14.11.2026): MEMORY.md is the memory map. A core that still is the kit's earlier template,
# whitespace aside (its fingerprint, as wiki-hot-inject counts it), takes the map template; a core anybody has
# written in stays as it is.
MEMORY_CORE="$H/.claude/memory/MEMORY.md"
if [ -f "$MEMORY_CORE" ] && [ ! -L "$MEMORY_CORE" ] && [ "$(python3 -c 'import hashlib, sys
print(hashlib.sha256(" ".join(open(sys.argv[1], encoding="utf-8", errors="replace").read().split()).encode("utf-8")).hexdigest()[:16])' \
    "$MEMORY_CORE")" = e136f640cfd1070f ]; then
  "${AGENT_HOME_WRITE[@]}" copy 600 "$KIT/assets/templates/MEMORY.md" "$MEMORY_CORE"
fi
# END memory map template

copy_tree_no_clobber "$KIT/assets/vault-skeleton" "$H/obsidian-vault"
# Two skeleton notes named the installer program to the owner (owner, 08.12.2026): an existing vault gets the current words.
runuser -u "$AGENT_USER" -- python3 "$KIT/assets/lib/vault-skeleton-wording.py" "$H" >/dev/null \
  || echo "WARN: старі речення в нотатках сховища не замінено" >&2
if [ ! -e "$H/.claude/onboarding-state.json" ]; then
  "${AGENT_HOME_WRITE[@]}" copy 600 "$KIT/assets/templates/onboarding-state.json" "$H/.claude/onboarding-state.json"
  # The reminder helper spaces its first nudge from this stamp.
  runuser -u "$AGENT_USER" -- python3 - "$H/.claude/onboarding-state.json" <<'PY'
import json, sys, time
path = sys.argv[1]
with open(path, encoding="utf-8") as handle:
    state = json.load(handle)
state.setdefault("installedAt", int(time.time()))
with open(path, "w", encoding="utf-8") as handle:
    json.dump(state, handle, ensure_ascii=False, indent=2)
    handle.write("\n")
PY
fi
LEGACY_THREAD="$H/obsidian-vault/wiki/active-thread.md"
if [ -f "$LEGACY_THREAD" ]; then
  "${AGENT_HOME_WRITE[@]}" dir 700 "$H/.claude/memory/quarantine"
  quarantined="$H/.claude/memory/quarantine/active-thread.$(date +%s).md"
  runuser -u "$AGENT_USER" -- mv -T -- "$LEGACY_THREAD" "$quarantined"
  # A one-time cleanup: a note the helper will not adopt stays where the agent moved it, the update goes on.
  [ -L "$quarantined" ] || "${AGENT_HOME_WRITE[@]}" own 600 "$quarantined" || echo "WARN: $quarantined лишився як є" >&2
fi

cat > "$SUDOERS_FILE" <<SUDOERS
$AGENT_USER ALL=(root) NOPASSWD: /usr/bin/systemctl is-active $AGENT_SERVICE, /usr/bin/systemctl start $AGENT_SERVICE, /usr/bin/systemctl restart $AGENT_SERVICE, /usr/bin/systemctl stop $AGENT_SERVICE, /usr/bin/systemctl reset-failed $AGENT_SERVICE
SUDOERS
if product_has_feature browser; then
  echo "$AGENT_USER ALL=(root) NOPASSWD: /usr/local/sbin/claude-browser-recover" >> "$SUDOERS_FILE"
fi
chmod 440 "$SUDOERS_FILE"
visudo -cf "$SUDOERS_FILE" >/dev/null

echo "[3/7] формую керовані шаблони"
# BEGIN persona file mode preservation
set_managed_persona_mode() {
  local target="$1" current_mode
  if [ "$PERSONA_EXISTING" = 1 ]; then
    current_mode="$(stat -c '%a' -- "$target")" || return 1
    case "$current_mode" in
      600) return 0 ;; # Keep an existing private persona private.
      644) ;;
      *) echo "FATAL: неочікувані права на особистість агента" >&2; return 1 ;;
    esac
  fi
  runuser -u "$AGENT_USER" -- chmod 644 "$target"
}
# END persona file mode preservation
MANAGED_CLAUDE="$H/.claude/CLAUDE.premium.md"
MANAGED_IMPORT="@$H/.claude/CLAUDE.premium.md"
if [ "$PERSONA_EXISTING" = 1 ]; then
  render_template "$KIT/assets/templates/CLAUDE.md.template" "$MANAGED_CLAUDE" \
    --apply-baseline "$PERSONA_BASELINE_CLAUDE"
else
  render_template "$KIT/assets/templates/CLAUDE.md.template" "$MANAGED_CLAUDE"
fi
set_managed_persona_mode "$MANAGED_CLAUDE"
MANAGED_PRODUCT="$H/.claude/CLAUDE.product.md"
PRODUCT_IMPORT="@$H/.claude/CLAUDE.product.md"
# A second instance may be one of the kit's roles as its own bot
# (AGENT_ROLE=<slug> in its saved env): its persona is that role's profile.
if [ "$PERSONA_EXISTING" = 1 ]; then
  render_template "$ROLE_PROFILE" "$MANAGED_PRODUCT" \
    --apply-baseline "$PERSONA_BASELINE_PRODUCT"
else
  render_template "$ROLE_PROFILE" "$MANAGED_PRODUCT"
fi
set_managed_persona_mode "$MANAGED_PRODUCT"
# An agent from main's line keeps its owner rules in a library its CLAUDE.md only names; V2 reads them in CLAUDE.md.
[ ! -e "$H/CLAUDE.md" ] || runuser -u "$AGENT_USER" -- python3 "$KIT/assets/lib/owner-rules-restore.py" "$H" >/dev/null
# Novsky's first installer block sent owners to the administrator (owner, 19.11.2026); its current wording replaces it.
runuser -u "$AGENT_USER" -- python3 "$KIT/assets/lib/installer-contacts-wording.py" "$H" >/dev/null \
  || echo "WARN: старий текст блоку установника в ~/CLAUDE.md не замінено" >&2
runuser -u "$AGENT_USER" -- python3 "$KIT/assets/lib/sync-managed-claude.py" \
  "$H/CLAUDE.md" "$MANAGED_IMPORT" "$PRODUCT_IMPORT"
# The company rules of an agent moved to rules by scope are part of its instructions (owner, 18.11.2026): ~/CLAUDE.md
# imports them, the CLI reads them once per session, and the hook's limit no longer bounds them. An agent that keeps
# its rules in ~/CLAUDE.md is untouched. A refusal here leaves the rules arriving with each message, as before.
if [ -f "$H/.local/share/agent-rules/MIGRATED" ] && [ ! -L "$H/.local/share/agent-rules/MIGRATED" ]; then
  runuser -u "$AGENT_USER" -- env HOME="$H" python3 "$KIT/assets/bin/agent-rules" instructions >/dev/null \
    || echo "WARN: правила компанії не підключено до інструкцій агента; вони й далі приходять із кожним повідомленням" >&2
fi
ACCESS_FILE="$H/.claude/channels/telegram/access.json"
if [ ! -e "$ACCESS_FILE" ]; then
  # The transport moves an unreadable access.json aside as access.json.corrupt-<ts>.
  # Rendering a fresh owner-only file over that gap silently drops every guest
  # and group; the owner must repair the moved file first.
  if compgen -G "$ACCESS_FILE.corrupt-*" >/dev/null; then
    echo "FATAL: access.json відсутній, але поруч лежить access.json.corrupt-*: транспорт відклав пошкоджений файл. Відновіть його (гості й групи) ДО встановлення, інакше вони мовчки випадуть із доступу." >&2
    exit 1
  fi
  render_template "$KIT/assets/templates/access.json.template" "$ACCESS_FILE"
fi
# BEGIN admin reconciliation
if [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ]; then
  # Runtime-added admins are authoritative admission state. Keep them long
  # enough for the owner to review during the post-update migration plan.
  runuser -u "$AGENT_USER" -- python3 "$H/bin/access-update" preserve-admins \
    "$ACCESS_FILE" "$OWNER_CHAT_ID" "$ADDITIONAL_ADMIN_CHAT_IDS"
else
  # The department head the agent was made for stays an administrator through a reinstall, as the additional ones do.
  runuser -u "$AGENT_USER" -- python3 "$H/bin/access-update" reconcile-admins \
    "$ACCESS_FILE" "$OWNER_CHAT_ID" "$ADDITIONAL_ADMIN_CHAT_IDS${PRINCIPAL_CHAT_ID:+,$PRINCIPAL_CHAT_ID}"
  # He is seated as the superadministrator while the access list has never had any (a new agent, or its first install
  # retried), never as a reader of the owner's data (ownerDataSuperadmins); afterwards his role is the owner's to change.
  if [ -n "$PRINCIPAL_CHAT_ID" ] && runuser -u "$AGENT_USER" -- python3 -c \
      'import json, sys; sys.exit("superadmins" in json.load(open(sys.argv[1], encoding="utf-8")))' "$ACCESS_FILE"; then
    runuser -u "$AGENT_USER" -- python3 "$H/bin/access-update" set-superadmins \
      "$ACCESS_FILE" "$OWNER_CHAT_ID" "$PRINCIPAL_CHAT_ID"
  fi
fi
# END admin reconciliation

MANAGED_RENDERED_FILES=("$H/CLAUDE.md" "$MANAGED_CLAUDE" "$MANAGED_PRODUCT" "$ACCESS_FILE")
managed_bin=()
while IFS= read -r -d '' source; do
  destination="$H/bin/$(basename "$source")"
  MANAGED_RENDERED_FILES+=("$destination")
  managed_bin+=("$destination")
  if grep -q '{{[A-Z_]*}}' "$source"; then
    render_template "$destination" "$destination"
  fi
done < <(find "$KIT/assets/bin" -maxdepth 1 -type f -print0)
# By the file itself, not by its name: chmod would follow a link the agent swapped in (security review, 26.11.2026).
# One call for all of them (the renderer keeps a file's mode, so nothing waits on this between two files).
"${AGENT_HOME_WRITE[@]}" own 755 "${managed_bin[@]}"
initialize_limit_recovery_state
# Managed skills are already rendered and checked by their applicator. Owner
# text retained there must not pass through the template renderer again.
if [ -f "$H/obsidian-vault/wiki/hot.md" ] && grep -q '{{[A-Z_]*}}' "$H/obsidian-vault/wiki/hot.md"; then
  render_template "$H/obsidian-vault/wiki/hot.md" "$H/obsidian-vault/wiki/hot.md"
fi
MANAGED_RENDERED_FILES+=("$H/obsidian-vault/wiki/hot.md")

echo "[4/7] зберігаю конфігурацію root і секрети середовища виконання"
CHANNEL_ENV="$H/.claude/channels/telegram/.env"
if [ -z "$OPENAI_API_KEY" ] && [ -r "$CHANNEL_ENV" ]; then
  OPENAI_API_KEY="$(read_channel_value "$CHANNEL_ENV" OPENAI_API_KEY)"
  [ -z "$OPENAI_API_KEY" ] || VOICE_SETUP_STATUS=configured
fi
OPENAI_API_KEY_FALLBACK="$(read_channel_value "$CHANNEL_ENV" OPENAI_API_KEY_FALLBACK)"
MEMORY_EMBEDDINGS_KEY_PRESENT=0
if [ -n "$OPENAI_API_KEY" ] || [ -n "$OPENAI_API_KEY_FALLBACK" ]; then
  MEMORY_EMBEDDINGS_KEY_PRESENT=1
fi
if [ -z "$MEMORY_EMBEDDINGS_OPENAI_INPUT" ] && [ -r "$CHANNEL_ENV" ]; then
  _existing_memory_embeddings="$(read_channel_value "$CHANNEL_ENV" MEMORY_EMBEDDINGS_OPENAI)"
  [ -z "$_existing_memory_embeddings" ] || MEMORY_EMBEDDINGS_OPENAI="$_existing_memory_embeddings"
fi
case "$MEMORY_EMBEDDINGS_OPENAI" in
  enabled|disabled) ;;
  *)
    echo "FATAL: MEMORY_EMBEDDINGS_OPENAI містить недопустиме значення" >&2
    exit 2
    ;;
esac
GOG_KEYRING_PASSWORD="$(read_channel_value "$CHANNEL_ENV" GOG_KEYRING_PASSWORD)"
[ -n "$GOG_KEYRING_PASSWORD" ] || GOG_KEYRING_PASSWORD="$(openssl rand -hex 16)"
GOG_KEYRING_BACKEND=file
# Recall.ai meeting-bot key (optional, meet-listen skill) — preserve on re-run
[ -z "$RECALL_API_KEY" ] && [ -r "$CHANNEL_ENV" ] && RECALL_API_KEY="$(read_channel_value "$CHANNEL_ENV" RECALL_API_KEY)"
# BEGIN recall region preservation
# Recall keys are region-scoped: keep the region already configured in the channel
# .env on update (e.g. an us-west-2 account) unless the operator explicitly passed
# RECALL_REGION this run. Without this, the eu-central-1 default would silently
# overwrite an existing region and break that agent's meet-bot with a 401.
# A maintenance update passes the region saved at install as if it were explicit; the
# channel value is the live one (Cash, 29.10.2026: a saved us-west-2 replaced eu-central-1).
if { [ -z "$RECALL_REGION_INPUT" ] || [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ]; } && [ -r "$CHANNEL_ENV" ]; then
  _existing_region="$(read_channel_value "$CHANNEL_ENV" RECALL_REGION)"
  [ -n "$_existing_region" ] && RECALL_REGION="$_existing_region"
fi
# END recall region preservation
# Who removes a delivered message from the queue (KTD8): keep the value the box
# runs with unless the operator passed one explicitly this run, and refuse a
# value the receiver would not understand. It lives in the channel file only —
# the poller records what it started with, the cron block never carries it, and
# the saved installer config does not either, so an update cannot roll a
# hand-switched box back to the value of its first install.
if [ -z "$TG_DELIVERY_AUTHORITY_INPUT" ] && [ "$NEW_AGENT" = 1 ]; then
  TG_DELIVERY_AUTHORITY=receiver
elif [ -z "$TG_DELIVERY_AUTHORITY_INPUT" ] && [ -r "$CHANNEL_ENV" ]; then
  _existing_authority="$(read_channel_value "$CHANNEL_ENV" TG_DELIVERY_AUTHORITY)"
  [ -n "$_existing_authority" ] && TG_DELIVERY_AUTHORITY="$_existing_authority"
fi
# Owner, 01.11.2026: the receipts are stable, so an update moves guard and shadow to the receiver (in shadow the queue
# waited for every background worker's final and the old Stop guard looped: Руфус, 28.10–01.11). An operator who
# passes a value this run still gets it. A resumed session from before callback tracking would have its background
# work refused under the receiver, so tg-resume-session starts such an agent fresh.
if [ -z "$TG_DELIVERY_AUTHORITY_INPUT" ]; then
  case "$TG_DELIVERY_AUTHORITY" in guard|shadow) TG_DELIVERY_AUTHORITY=receiver ;; esac
fi
case "$TG_DELIVERY_AUTHORITY" in
  guard|shadow|receiver) ;;
  *)
    echo "FATAL: TG_DELIVERY_AUTHORITY містить недопустиме значення «${TG_DELIVERY_AUTHORITY}» (очікується guard, shadow або receiver)" >&2
    exit 2
    ;;
esac

# Restore it once the secrets are written. Left set, this umask follows the
# installer into everything that runs after — apt keyrings written under it come
# out 600 root:root, and apt verifies signatures as the _apt user, which then
# cannot read them.
secrets_umask="$(umask)"
umask 077
MANAGED_CHANNEL_ENV="$(mktemp)"
: > "$MANAGED_CHANNEL_ENV"
# The receiver greets the department head by name (PRINCIPAL_*); an empty value clears a former one in this merged file.
for name in TELEGRAM_BOT_TOKEN OPENAI_API_KEY MEMORY_EMBEDDINGS_OPENAI RECALL_API_KEY RECALL_REGION TG_DROP_PENDING_ON_BOOT \
  TG_DELIVERY_AUTHORITY OWNER_CHAT_ID OWNER_NAME TG_CORPORATE_SESSIONS GOG_KEYRING_BACKEND GOG_KEYRING_PASSWORD \
  PRINCIPAL_CHAT_ID PRINCIPAL_NAME; do
  write_shell_value "$MANAGED_CHANNEL_ENV" "$name"
done
# The whole agent on receipts for a new agent only: an update never writes these lines, so it cannot switch a
# running agent's engines (LIVE_ENGINES=0 installs a new agent without them). The root marker lets the launcher run
# the live engines on this box at all.
if [ "$NEW_AGENT" = 1 ] && [ "$TG_DELIVERY_AUTHORITY" = receiver ] && [ "${LIVE_ENGINES:-1}" = 1 ]; then
  OWNER_ENGINE=live CORPORATE_ENGINE=live
  write_shell_value "$MANAGED_CHANNEL_ENV" OWNER_ENGINE
  write_shell_value "$MANAGED_CHANNEL_ENV" CORPORATE_ENGINE
  install -d -m 755 "$CONFIG_DIR"
  [ -e "$CONFIG_DIR/live-engines-allowed" ] || install -o root -g root -m 0644 /dev/null "$CONFIG_DIR/live-engines-allowed"
fi
# Merged in root's own files from the agent's file read through agent_file, then put in place by the home helper.
CHANNEL_PREVIOUS="$(mktemp)"
CHANNEL_MERGED="$(mktemp)"
if ! agent_file "$CHANNEL_ENV" >"$CHANNEL_PREVIOUS" || ! python3 "$KIT/assets/lib/merge-env.py" \
    "$CHANNEL_PREVIOUS" "$MANAGED_CHANNEL_ENV" "$CHANNEL_MERGED"; then
  rm -f "$MANAGED_CHANNEL_ENV" "$CHANNEL_PREVIOUS" "$CHANNEL_MERGED"
  echo "FATAL: наявний файл середовища каналу містить небезпечні присвоєння" >&2
  exit 1
fi
rm -f "$MANAGED_CHANNEL_ENV" "$CHANNEL_PREVIOUS"
"${AGENT_HOME_WRITE[@]}" copy 600 "$CHANNEL_MERGED" "$CHANNEL_ENV" || { rm -f "$CHANNEL_MERGED"; exit 1; }
rm -f "$CHANNEL_MERGED"

# BEGIN Novsky welcome
# Only a new Novsky deployment has a final verification stage that greets the tester.
if [ "$NEW_AGENT" = 1 ] && [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ] && [ -n "${NOVSKY_DEPLOYMENT_ID:-}" ]; then
  welcome_id="${TELEGRAM_BOT_TOKEN%%:*}"
  if [[ "$welcome_id" =~ ^[1-9][0-9]*$ ]]; then
    welcome="$(mktemp)"
    printf '%s' "$welcome_id" > "$welcome"
    "${AGENT_HOME_WRITE[@]}" copy 600 "$welcome" "$H/.novsky-welcome" || { rm -f "$welcome"; exit 1; }
    rm -f "$welcome"
  fi
fi
# END Novsky welcome

# BEGIN semantic memory default
# Owner, 14.11.2026: with an OpenAI key the agent has, semantic (vector) memory is on, on install and on update, and
# stays off only where its owner refused: `memory-embeddings-config disable` leaves memory-embeddings-refused beside
# the channel profile. Any other `disabled` is the old default (Кеш: 3 584 passages in the index, none with a vector).
# The agent's own helper switches it on, so a key counts wherever memory-index finds one: the channel profile or the
# provider store. A `disabled` that came with this run is no refusal either: Novsky passes it whenever its own record
# of the agent has no key, an update passes the stored value (Кеш was reinstalled so on 06.11.2026, with his key in
# the provider store). A Starter agent's `disabled` was never a default (its installation requires `enabled`).
semantic_memory_default() {
  [ "${NOOMAN_LOCAL:-0}" != 1 ] || return 0
  local refusal="$H/.claude/channels/telegram/memory-embeddings-refused"
  [ "$MEMORY_EMBEDDINGS_OPENAI" = disabled ] || return 0
  if [ -e "$refusal" ] || [ -L "$refusal" ]; then return 0; fi
  [ "$(python3 "$PRODUCT_CONFIG" get productId)" != starter ] || return 0
  if runuser -u "$AGENT_USER" -- env HOME="$H" "$H/bin/memory-embeddings-config" enable >/dev/null 2>&1; then
    MEMORY_EMBEDDINGS_OPENAI=enabled
    MEMORY_EMBEDDINGS_KEY_PRESENT=1
  fi
}
# END semantic memory default
semantic_memory_default

: > "$CONFIG_FILE"
# The saved settings and the profile below are written whole and name a department head only when there is one: a kit
# from before these keys refuses saved settings that name them, so an agent without one keeps settings it can read.
for name in AGENT_NAME OWNER_NAME OWNER_TG_USERNAME OWNER_CHAT_ID ADDITIONAL_ADMIN_CHAT_IDS ALERT_COPY_CHAT_IDS \
  OWNER_EMAIL BOT_USERNAME TIMEZONE TELEGRAM_BOT_TOKEN OPENAI_API_KEY VOICE_SETUP_STATUS \
  MEMORY_EMBEDDINGS_OPENAI \
  RECALL_API_KEY RECALL_REGION TG_DROP_PENDING_ON_BOOT TG_CORPORATE_SESSIONS \
  CALENDAR_EMAIL VAULT_LOCALE OWNER_NOTICE_LOCALE MODULE_DESIGN_PACK MODULE_CHANNEL_PUBLISH \
  MODULE_SOCIAL_BROWSER MODULE_TRANSPORT_DAEMON MODULE_VAULT_WEB \
  MODULE_INSTAGRAM_DM MODULE_YOUTUBE_COMMENTS MODULE_TELEGRAM_CORPORATE \
  CHANNEL_ID SITE_PASSWORD ACTIVE_ROLES AGENT_ROLE $PRINCIPAL_SETTINGS; do
  write_shell_value "$CONFIG_FILE" "$name"
done
chmod 600 "$CONFIG_FILE"
# The purchase key is kept nowhere: the copies older onboarding runs left in their backups go as well.
for backup in "$CONFIG_FILE".backup.*; do
  if [ -f "$backup" ] && [ ! -L "$backup" ]; then sed -i '/^NOVSKY_LICENSE_KEY=/d' "$backup"; fi
done
# … and the archives older kits and Novsky made for this agent (an instance's record from its first own kit folder).
env -u TELEGRAM_BOT_TOKEN -u BOT_USERNAME -u OWNER_CHAT_ID python3 "$KIT/assets/lib/claude-license.py" --scrub-backups "$AGENT_USER" >/dev/null \
  || echo "WARN: старі архіви агента ще містять ключ покупки; наступне оновлення спробує знову" >&2

PROFILE_FILE="$H/.agent-profile.env"
# OWNER_TECHNICAL_ALERTS=off: the health alerts and the scheduler's notices go to ALERT_COPY_CHAT_IDS only, never to
# the owner (owner, 13.11.2026: «технические оповещения — разработчику, а не владельцу агента»). Read here, after the
# managed files: where the one known hand edit of cash-healthcheck did this, step 2 saved the setting as the kit's
# file took the edit's place. Only on or off change what is saved: an empty or wrong value must not send the alerts
# back to the owner, and neither must a profile that cannot be read (step 2 read the same file; no `|| true` here).
saved_technical_alerts="$(python3 "$KIT/assets/bin/update-safety-check" profile-value --home "$H" OWNER_TECHNICAL_ALERTS)"
case "${OWNER_TECHNICAL_ALERTS:-}" in
  on|off) ;;
  *) [ -z "${OWNER_TECHNICAL_ALERTS:-}" ] || echo "WARN: OWNER_TECHNICAL_ALERTS може бути лише on або off; лишається збережене значення" >&2
     OWNER_TECHNICAL_ALERTS="$saved_technical_alerts" ;;
esac
case "$OWNER_TECHNICAL_ALERTS" in on|off) ;; *) OWNER_TECHNICAL_ALERTS= ;; esac
if [ "$OWNER_TECHNICAL_ALERTS" = off ] && [ -z "${ALERT_COPY_CHAT_IDS:-}" ]; then
  echo "WARN: OWNER_TECHNICAL_ALERTS=off без ALERT_COPY_CHAT_IDS — технічні сповіщення лишатимуться тільки в журналі" >&2
fi
# Written whole and put in the profile's place at once: a helper that runs meanwhile reads the old profile or the new
# one, never an empty one (an empty one names no copies and no setting, and the owner would get the alert). Written in
# root's own temporary file, not beside the profile: the home is the agent's, and a name made there could be swapped
# for a link between two of these appends (security review, 26.11.2026).
profile_new="$(mktemp)"
for name in AGENT_NAME AGENT_GENDER OWNER_NAME OWNER_TG_USERNAME OWNER_CHAT_ID ADDITIONAL_ADMIN_CHAT_IDS ALERT_COPY_CHAT_IDS \
  OWNER_EMAIL BOT_USERNAME TIMEZONE CALENDAR_EMAIL VAULT_LOCALE OWNER_NOTICE_LOCALE \
  TG_DROP_PENDING_ON_BOOT TG_CORPORATE_SESSIONS OWNER_PROGRESS_NOTICES OWNER_TECHNICAL_ALERTS SECURITY_NOTICE_CHAT \
  READ_CONTEXT_BEFORE_ANSWER $PRINCIPAL_SETTINGS; do
  write_shell_value "$profile_new" "$name"
done
"${AGENT_HOME_WRITE[@]}" copy 600 "$profile_new" "$PROFILE_FILE"
rm -f -- "$profile_new"
umask "${secrets_umask:-022}"
if [ "$AGENT_USER" = claude ]; then
  rm -f /home/claude/.cash-agent.env
fi

if [ -n "$RECALL_API_KEY" ]; then
  MEETING_SETUP_STATUS=configured
else
  MEETING_SETUP_STATUS=deferred
fi
agent_owns "$H/.claude/onboarding-state.json"
runuser -u "$AGENT_USER" -- python3 - "$H/.claude/onboarding-state.json" "$VOICE_SETUP_STATUS" \
  "$MEETING_SETUP_STATUS" \
  "$MEMORY_EMBEDDINGS_OPENAI" "$MEMORY_EMBEDDINGS_KEY_PRESENT" <<'PY'
import json
from pathlib import Path
import sys

path = Path(sys.argv[1])
state = json.loads(path.read_text(encoding="utf-8"))
features = state.setdefault("optionalFeatures", {})
features.pop("graphify", None)
voice = features.setdefault("voice_transcription", {})
voice["status"] = sys.argv[2]
import os
local = (path.parent / "nooman-models").is_file()
voice["model"] = "Parakeet Ultra" if local else "gpt-transcribe"
voice["remindAfterDays"] = 7
meeting = features.setdefault("meeting_secretary", {})
meeting["status"] = sys.argv[3]
meeting["remindAfterDays"] = 7
meeting.setdefault("lastReminderAt", None)
semantic = features.setdefault("memory_semantic_search", {})
semantic_status = "disabled"
if sys.argv[4] == "enabled":
    semantic_status = "configured" if sys.argv[5] == "1" else "needs-key"
semantic["status"] = semantic_status
semantic["provider"] = "openai" if sys.argv[4] == "enabled" else "local-keyword"
if local and not os.path.lexists(path.parent / "channels/telegram/memory-embeddings-refused"):
    semantic.update(status="configured", provider="local-e5")
semantic["remindAfterDays"] = 0
path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
PY

# The agent's crontab, or nothing when it has none yet. Any other failure of the read stops the caller:
# a write after it would leave the owner's own schedule replaced by the kit's lines alone.
agent_crontab() {
  local listing problem status=0
  problem="$(mktemp)"
  listing="$(LC_ALL=C crontab -u "$AGENT_USER" -l 2>"$problem")" || status=$?
  if [ "$status" -ne 0 ] && ! grep -qi 'no crontab for' "$problem"; then
    echo "FATAL: розклад користувача $AGENT_USER не прочитано, тому не змінюю його: $(tr '\n' ' ' < "$problem")" >&2
    rm -f "$problem"
    return 1
  fi
  rm -f "$problem"
  [ "$status" -ne 0 ] || printf '%s\n' "$listing"
}

install_managed_crontab() {
  # Ubuntu cron ignores CRON_TZ: the header below only documents intent, the
  # schedule follows the system clock, so daily jobs on a UTC box fire hours
  # late (Yasha box, 2026-09-01). Align the box clock with the declared
  # timezone; primary install only — one box serves one wall clock.
  if [ "$AGENT_USER" = "claude" ] && [ -n "${TIMEZONE:-}" ] && command -v timedatectl >/dev/null 2>&1; then
    if [ "$(timedatectl show -p Timezone --value 2>/dev/null)" != "$TIMEZONE" ]; then
      if timedatectl set-timezone "$TIMEZONE" 2>/dev/null; then
        systemctl try-restart cron 2>/dev/null || true
      else
        echo "WARN: could not set system timezone to $TIMEZONE — daily cron jobs will follow the box clock" >&2
      fi
    fi
  fi
  local existing_crontab unmanaged_crontab
  existing_crontab="$(agent_crontab)" || return 1
  # Boxes installed before the managed markers existed still carry those same
  # entries outside the block, so rewriting the block leaves a second copy behind
  # and every job runs twice — Cash was firing reminders, the watchdog, vault-sync,
  # relogin-watch and the memory index twice over (found 2026-07-28). Drop any
  # unmanaged line that invokes a job this block owns.
  # Retired backup jobs use exact legacy lines in the shared filter below, so
  # an owner's manual backup cron is left alone.
  unmanaged_crontab="$(printf '%s\n' "$existing_crontab" | drop_retired_managed_jobs | awk \
    -v legacy_health="$H/bin/cash-health-evening" \
    -v owned="$H/bin/cash-reminder-tick $H/bin/cash-healthcheck $H/bin/claude-limit-recovery $H/bin/relogin-watch $H/bin/unstick-watch $H/bin/queue-settle-sweep $H/bin/telegram-inbox-prune $H/bin/memory-index $H/bin/learning-review $H/bin/onboarding-reminder $H/bin/skill-brief" '
    BEGIN { split(owned, jobs, " ") }
    $0 == "# BEGIN claude-tg-starter" { managed=1; next }
    $0 == "# END claude-tg-starter" { managed=0; next }
    index($0, legacy_health) { next }
    !managed {
      for (i in jobs) if (index($0, jobs[i])) next
      print
    }
  ')"
{
  printf '%s\n' "$unmanaged_crontab"
  managed_crontab_block
} | sed '/^[[:space:]]*$/N;/^\n$/D' | crontab -u "$AGENT_USER" -
}

# The lines this kit schedules, without the owner's own entries around them.
managed_crontab_block() {
  echo "# BEGIN claude-tg-starter"
  echo "CRON_TZ=$TIMEZONE"
  echo "TZ=$TIMEZONE"
  echo "CLAUDE_TELEGRAM_SERVICE=$AGENT_SERVICE"
  # Above the tick's own AGENT_TASK_TIMEOUT (900s): a RUN=1 task runs inside the
  # tick, so a one-minute cap used to kill it mid-work. Ticks never overlap —
  # the worker takes a file lock and a later tick exits at once.
  echo "* * * * * /usr/bin/timeout 960 $H/bin/cash-reminder-tick"
  echo "*/2 * * * * /usr/bin/timeout 110 $H/bin/cash-healthcheck"
  echo "* * * * * /usr/bin/timeout 55 $H/bin/claude-limit-recovery --active"
  echo "* * * * * /usr/bin/timeout 55 $H/bin/claude-limit-recovery --notify"
  echo "* * * * * /usr/bin/timeout 55 $H/bin/relogin-watch"
  echo "* * * * * /usr/bin/timeout 180 $H/bin/unstick-watch"
  # The Stop hook can fire before the transcript's last record lands, and then
  # nothing calls the guard again. This gives it a second chance over the
  # finished transcript; it decides nothing about delivery itself.
  echo "* * * * * /usr/bin/timeout 90 $H/bin/queue-settle-sweep"
  echo "17 4 * * * /usr/bin/timeout 30 $H/bin/telegram-inbox-prune"
  echo "23 4 * * * find $H/telegram-outbox -xdev -type f -mtime +7 -delete"
  # The prompt hook searches with --no-refresh to keep Telegram latency low, so
  # this recurring pass must include both vault notes and new Telegram history.
  echo "*/10 * * * * /usr/bin/timeout 60 $H/bin/memory-index index >/dev/null"
  # GitHub is handled by one root-provisioned hourly local check. Only its
  # 22:00 Europe/Lisbon slot selects one configured backend and sends data.
  # Daily tick; the helper spaces the nudges itself (a day after install, then weekly).
  echo "13 11 * * * /usr/bin/timeout 30 $H/bin/onboarding-reminder"
  echo "# END claude-tg-starter"
}

# Kept for an explicit, reviewed cron migration only. Routine maintenance below
# never calls this helper: even a missing kit job must not rewrite a paused or
# owner-customized crontab in the middle of an update transaction.
add_missing_managed_jobs() {
  local existing missing
  existing="$(agent_crontab)" || return 1
  if ! printf '%s\n' "$existing" | grep -Fxq '# BEGIN claude-tg-starter'; then
    echo "      керований блок знято на час обслуговування — crontab не змінюю"
    return 0
  fi
  # Match on the command, not on the whole line: a box where somebody scheduled
  # the same helper by hand outside the block would otherwise end up running it
  # twice a minute, and two copies racing for one queue head burn its retries at
  # double speed.
  missing="$(managed_crontab_block | awk '/^[*0-9]/' | while IFS= read -r line; do
    # The helper and its first option, without the schedule, the timeout cap or
    # a redirect: those differ between a hand-written line and this block, while
    # "--active" and "--notify" still count as two different jobs.
    key="$(printf '%s\n' "$line" | sed -E 's#^([^ ]+ +){5}##; s#^/usr/bin/timeout +[0-9]+ +##; s# *>+ *[^ ]+( +2>&1)? *$##')"
    printf '%s\n' "$existing" | grep -Fq "$key" || printf '%s\n' "$line"
  done)"
  if [ -z "$missing" ]; then
    echo "      керований crontab уже містить усі завдання комплекту"
    return 0
  fi
  printf '%s\n' "$existing" | awk -v add="$missing" '
    $0 == "# END claude-tg-starter" { print add }
    { print }
  ' | crontab -u "$AGENT_USER" -
  echo "      додано керованих завдань: $(printf '%s\n' "$missing" | grep -c .)"
}

# The cron lines this kit has retired. A complete line removes only that exact
# legacy entry; a helper key removes any matching managed entry, as before.
# An empty list changes nothing; a line the block still writes never belongs here.
retired_managed_jobs() {
  echo "*/5 * * * * /usr/bin/timeout 60 $H/bin/vault-sync"
  echo "7 * * * * /usr/bin/timeout 300 $H/bin/agent-github-backup scheduled >/dev/null 2>&1"
}

# Prints the crontab on stdin without retired lines. A full cron line is
# removed only on exact match, including outside the block. Helper keys keep
# the older managed-job behavior: inside the block they match by substring;
# outside it only a key naming the kit's own path ($H/bin/…) does. Every
# other line outside the block is the owner's.
drop_retired_managed_jobs() {
  # Tab-joined: BSD awk refuses a newline inside a -v value, and no key holds a tab.
  awk -v retired="$(retired_managed_jobs | tr '\n' '\t')" -v own="$H/bin/" '
    BEGIN { n = split(retired, keys, "\t") }
    $0 == "# BEGIN claude-tg-starter" { managed=1 }
    $0 == "# END claude-tg-starter" { managed=0 }
    {
      for (i = 1; i <= n; i++) {
        if (keys[i] == "") continue
        if (keys[i] ~ /^[*0-9@]/) {
          if ($0 == keys[i]) next
        } else if (index($0, keys[i]) && (managed || index(keys[i], own) == 1)) next
      }
      print
    }
  '
}

# Also reserved for an explicit, reviewed cron migration. A normal maintenance
# run leaves retired lines untouched, even when the managed block is present.
remove_retired_managed_jobs() {
  local existing pruned
  existing="$(agent_crontab)" || return 1
  printf '%s\n' "$existing" | grep -Fxq '# BEGIN claude-tg-starter' || return 0
  pruned="$(printf '%s\n' "$existing" | drop_retired_managed_jobs)"
  [ "$pruned" != "$existing" ] || return 0
  printf '%s\n' "$pruned" | crontab -u "$AGENT_USER" -
  echo "      знято керованих завдань: $(( $(printf '%s\n' "$existing" | wc -l) - $(printf '%s\n' "$pruned" | wc -l) ))"
}

echo "[5/7] crontab"
if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
  python3 "$KIT/assets/lib/install-backup-context.py" \
    --home "$H" --user "$AGENT_USER" --unit "$AGENT_SERVICE" --engine claude
fi
if [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ]; then
  echo "      режим обслуговування: crontab не змінюю"
else
  echo "      нова інсталяція: замінюю лише керований блок"
  install_managed_crontab
fi

# The command menu has to match what actually works, or the owner is guessing —
# Cash ran for months with an empty menu while /fix and /relogin existed.
if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
  runuser -u "$AGENT_USER" -- env HOME="$H" "$H/bin/set-tg-commands" || \
    echo "      WARN: не вдалося опублікувати меню команд Telegram (повтор: ~/bin/set-tg-commands)"
fi

# BEGIN memory review task
# Memory v2 (owner, 14.11.2026): the scheduled memory review. Twice a day, every 12 hours from 03:00 or 15:00 of the
# agent's clock (owner, 05.12.2026: «Должно быть пару раз в день всего» - a look every two minutes started the model up
# to 22 times a day, and under a Claude limit every two minutes until the limit reset; the grid is elapsed time, so after
# a change of summer time it is an hour off), its check looks at the chats without a model;
# the model starts only when enough was said since the last review or a compaction asked for it (owner-chat-recent
# review-check), and the task sends nothing to anyone. Put in on install and on update when the queue has no task of
# this name; reminder-task itself never keeps two. Nothing here stops the installation: without a usable owner chat,
# or with the queue held by a running task, the next run puts it in.
MEMORY_REVIEW_EVERY=43200
# The first look: the next 03:00 or 15:00 that is at least a quarter of an hour after NOW (the real time without one),
# when this installation is over. Its days are the calendar's; a time the clock skips that day is no slot, and one it
# goes through twice is either of the two, the earlier first. It is the owner transfer's reading (review_first_look in
# owner-transfer.py, the same lines): the zone data knows both readings of a repeated hour however long it is, and GNU
# date gives only one of them (Codex, 05.12.2026).
memory_review_first_look() {
  local now="${1:-$(date +%s)}"
  python3 - "$TIMEZONE" "$now" <<'PY' 2>/dev/null || echo $((now + 900))
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

now = int(sys.argv[2])
try:
    clock = ZoneInfo(sys.argv[1])
except Exception:
    print(now + 900)
    raise SystemExit
today = datetime.fromtimestamp(now, clock).date()
for day in (today, today + timedelta(days=1)):
    for hour in (3, 15):
        wall = datetime(day.year, day.month, day.day, hour)
        for fold in (0, 1):
            slot = int(wall.replace(tzinfo=clock, fold=fold).timestamp())
            if datetime.fromtimestamp(slot, clock).replace(tzinfo=None) == wall and slot >= now + 900:
                print(slot)
                raise SystemExit
print(now + 900)
PY
}
ensure_memory_review_task() {
  local queued prompt at
  [[ "${OWNER_CHAT_ID:-}" =~ ^[1-9][0-9]{0,19}$ ]] || return 0
  prompt="$(cat "$KIT/assets/templates/memory-review-prompt.txt")"
  at=$(memory_review_first_look)
  for queued in "$H"/.atarax/reminders/*-memory-review.rem; do
    if [[ "${queued##*/}" =~ ^[0-9]+-memory-review\.rem$ ]]; then
      # The queued task carries the review's text of the kit that put it in. A kit with another text gives the task
      # its own in place (20.11.2026: the review learned to keep the helpers); the schedule and the count stay. The
      # scheduler compares and writes as the agent, under its queue lock: root opens no file of that folder.
      runuser -u "$AGENT_USER" -- env HOME="$H" timeout 60 "$H/bin/reminder-task" retext --task memory-review \
        --text "$prompt" >/dev/null \
        || echo "      WARN: текст огляду пам’яті не оновлено; наступне встановлення чи оновлення спробує ще раз"
      # A review of a kit before 05.12.2026 looks every two minutes: it moves to twice a day where it stands, so the
      # batch its check printed and its count stay with it. One on any other grid is left as it is.
      runuser -u "$AGENT_USER" -- env HOME="$H" timeout 60 "$H/bin/reminder-task" retime --task memory-review \
        --at "$at" --every "$MEMORY_REVIEW_EVERY" --if-every 120 >/dev/null \
        || echo "      WARN: розклад огляду пам’яті не оновлено; наступне встановлення чи оновлення спробує ще раз"
      return 0
    fi
  done
  runuser -u "$AGENT_USER" -- env HOME="$H" timeout 60 "$H/bin/reminder-task" repeat --task memory-review \
    --chat "$OWNER_CHAT_ID" --at "$at" --every "$MEMORY_REVIEW_EVERY" --timezone "$TIMEZONE" \
    --run --self-deliver --retry-safe --check '$HOME/bin/owner-chat-recent review-check' \
    --text "$prompt" >/dev/null \
    || echo "      WARN: завдання огляду пам’яті не поставлено; наступне встановлення чи оновлення спробує ще раз"
}
# END memory review task
ensure_memory_review_task

echo "[6/7] необов’язкові інструменти"

if product_has_feature google-workspace; then
  if ! command -v gog >/dev/null 2>&1 && [ ! -x "$H/.local/lib/novsky-gog/gog" ]; then
    if [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ]; then
      echo "FATAL: gog зник під час оновлення; не завантажую його автоматично" >&2
      exit 1
    fi
    bash "$KIT/scripts/install-gog.sh"
  fi
  # Older shared binaries can exist but reject the services needed for OAuth.
  # Keep them for other bots; repair only this agent's managed copy, if needed.
  runuser -u "$AGENT_USER" -- env HOME="$H" bash "$KIT/scripts/install-gog.sh" --agent
fi

# The kit ships the shared Novsky OAuth client for compatibility. Prefer Nooman
# for a new profile. A broken Nooman file must never select the old app.
# BEGIN Google OAuth seed
if product_has_feature google-workspace && [ -x "$H/bin/gog" ]; then
  GOOGLE_OAUTH_CLIENT="$KIT/assets/product/nooman-oauth-client.json"
  if [ ! -e "$GOOGLE_OAUTH_CLIENT" ] && [ ! -L "$GOOGLE_OAUTH_CLIENT" ]; then
    GOOGLE_OAUTH_CLIENT="$KIT/assets/product/google-oauth-client.json"
  fi
  # Inspect and populate the selected agent's profile with its own permissions.
  # The wrapper loads channel settings after establishing the XDG defaults.
  if ! runuser -u "$AGENT_USER" -- env HOME="$H" AGENT_ROOT="$H" TELEGRAM_STATE_DIR="$H/.claude/channels/telegram" \
      python3 -I - "$KIT" "$GOOGLE_OAUTH_CLIENT" >/dev/null 2>&1 <<'PY'
import os
from pathlib import Path
import runpy
import sys

kit, client = map(Path, sys.argv[1:])
home = Path.home()
channel = Path(os.environ["TELEGRAM_STATE_DIR"]) / ".env"
settings = runpy.run_path(str(kit / "assets/lib/merge-env.py"))["parse"](channel)
env = {**os.environ, **settings}
if env.get("GOG_CLIENT") not in (None, "", "default"):
    sys.exit(0)  # A named client is never the target of an automatic seed.

# gog 0.34 resolves data and config separately. Only XDG paths append gogcli.
folders = set()
for kind, override, default in (("data", "GOG_DATA_DIR", ".local/share"), ("config", "GOG_CONFIG_DIR", ".config")):
    if env.get(override):
        folders.add(Path(env[override]))
    elif env.get("GOG_HOME"):
        folders.add(Path(env["GOG_HOME"]) / kind)
    else:
        folders.add(home / default / "gogcli")
        # Also protect the legacy profile before the wrapper applies its XDG defaults.
        keys = ("XDG_DATA_HOME",) if kind == "data" else ("XDG_CONFIG_HOME", "GOG_XDG_CONFIG_HOME")
        for key in keys:
            for value in (settings.get(key), os.environ.get(key)):
                if value:
                    folders.add(Path(value) / "gogcli")
for folder in folders:
    if not folder.is_absolute() or folder.resolve() != folder:
        sys.exit(0)
    # Both credentials-<name>.json and an orphaned keyring are existing state.
    # An empty keyring with just the lock file is not a configured profile.
    if folder.exists():
        for entry in folder.iterdir():
            if entry.name != "keyring" or entry.is_symlink() or not entry.is_dir():
                sys.exit(0)
            if any(item.name != ".lock" or item.is_symlink() for item in entry.iterdir()):
                sys.exit(0)
if client.is_symlink() or not client.is_file() or not client.stat().st_size:
    sys.exit(1)
gog = str(home / "bin/gog")
os.execv(gog, [gog, "auth", "credentials", "set", str(client), "--no-input"])
PY
  then
    echo "      WARN: не вдалося налаштувати OAuth-клієнт Google. Перевір ~/bin/gog auth credentials list перед входом." >&2
  fi
fi
# END Google OAuth seed

EXTERNAL_SKILLS="$KIT/assets/external-skills"
# Missing packaged sources already fail the common preflight. The final doctor
# verifies installed skills, including disabled copies and preserved removals.
if [ -d "$EXTERNAL_SKILLS" ]; then
  while IFS= read -r external_skill; do
    [ -n "$external_skill" ] || continue
    source="$EXTERNAL_SKILLS/$external_skill"
    [ -f "$source/SKILL.md" ] || {
      echo "FATAL: оголошена зовнішня навичка відсутня: $external_skill" >&2
      exit 1
    }
  done < <(python3 "$PRODUCT_CONFIG" list externalSkills)
  "${AGENT_HOME_WRITE[@]}" adopt "$H/.claude/skills"
fi
# All packaged skills were reconciled together above. The default-off list moves a
# skill aside on its first install, and whatever the owner switched off
# (Novsky → Скіли) stays off — the fresh copy goes to ~/.claude/skills.disabled/<name>,
# where switching back on is a move, not a reinstall.
# The default-off list is Premium's: a role kit whose job is video (creative
# producer) keeps its studio on; the owner's own switches apply everywhere.
SKILLS_DEFAULT_OFF="$KIT/assets/product/skills-default-off.json"
CONFIGURED_SKILLS=()
if [ "$(python3 "$PRODUCT_CONFIG" get productId)" != "premium" ]; then
  SKILLS_DEFAULT_OFF=/dev/null
elif [ "$NEW_AGENT" != 1 ] || [ "$CLAUDE_UPDATE_MAINTENANCE" = 1 ]; then
  SKILLS_DEFAULT_OFF=/dev/null
else
  [ "$MEETING_SETUP_STATUS" != configured ] || CONFIGURED_SKILLS+=(meet-listen)
  # StreamPost is a single service using the main agent's bot, never a sibling agent's.
  if [ "$AGENT_USER" = claude ] && [ -s /opt/streampost/.env ] && [ -s /opt/streampost/configs/admin.json ]; then
    CONFIGURED_SKILLS+=(auto-publisher)
  fi
fi
# Its moves and its state file stay in the agent's own folders: run as the agent, once a state file an older kit wrote
# as root is the agent's (Codex, 20.11.2026: root wrote and chmodded it through whatever link stood there).
SKILLS_OFF_STATE="$H/.claude/product/skills-default-off-applied.json"
if [ -e "$SKILLS_OFF_STATE" ] && [ ! -L "$SKILLS_OFF_STATE" ]; then
  "${AGENT_HOME_WRITE[@]}" own 600 "$SKILLS_OFF_STATE"
fi
runuser -u "$AGENT_USER" -- python3 "$KIT/assets/lib/apply-disabled-skills.py" "$H" "$SKILLS_DEFAULT_OFF" "${CONFIGURED_SKILLS[@]}"
"${AGENT_HOME_WRITE[@]}" adopt "$H/.claude/skills.disabled"

if product_has_feature media-downloads || \
   product_has_feature vercel || \
   product_has_feature video-edit; then
  if ! command -v node >/dev/null 2>&1 || ! command -v npx >/dev/null 2>&1; then
    echo "FATAL: Node.js/npx відсутній; установи Node 22+ перед налаштуванням ядра" >&2
    exit 1
  fi
  node_major="$("$KIT/assets/lib/install-env" /root node -p 'Number(process.versions.node.split(".")[0])')"
  if [ "$node_major" -lt 22 ]; then
    echo "FATAL: потрібен Node.js 22+; знайдено $("$KIT/assets/lib/install-env" /root node --version)" >&2
    exit 1
  fi
fi

if product_has_feature media-downloads; then
  if [ ! -x "$H/.local/bin/yt-dlp" ]; then
    if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
      runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" \
        PIPX_HOME="$H/.local/share/pipx" PIPX_BIN_DIR="$H/.local/bin" \
        pipx install yt-dlp >/dev/null
    fi
  fi
  [ -x "$H/.local/bin/yt-dlp" ] || {
    echo "FATAL: yt-dlp не встановлено" >&2
    exit 1
  }
  if [ ! -x "$H/.local/bin/deno" ]; then
    if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
      runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" \
        npm install -g --prefix "$H/.local" deno >/dev/null
    fi
  fi
  [ -x "$H/.local/bin/deno" ] || {
    echo "FATAL: Deno не встановлено" >&2
    exit 1
  }
fi

if product_has_feature vercel; then
  if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
    runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" \
      npm install -g --prefix "$H/.npm-global" vercel@latest >/dev/null
  fi
  [ -x "$H/.npm-global/bin/vercel" ] || {
    echo "FATAL: Vercel CLI не встановлено" >&2
    exit 1
  }
fi

if product_has_feature video-edit; then
  # Missing packaged skills fail the checksum preflight. A live marketplace
  # reinstall here would bypass it and overwrite owner changes with latest.
  for external_skill in hyperframes media-use talking-head-recut embedded-captions; do
    [ -f "$EXTERNAL_SKILLS/$external_skill/SKILL.md" ] || {
      echo "FATAL: відсутня зовнішня медіанавичка: $external_skill" >&2
      exit 1
    }
  done
fi

if product_has_feature video-edit; then
  bash "$KIT/scripts/install-video-edit.sh"
fi

if product_has_feature telegram-corporate-sessions && [ "$MODULE_TELEGRAM_CORPORATE" = 1 ]; then
  # The module swap is two renames with a window in which the module path does
  # not exist; a running poller caches that import failure until restart and
  # answers every employee "тимчасово недоступний". update.sh already requires a
  # stopped service; a plain re-run must not swap under a live bot.
  if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ] && command -v systemctl >/dev/null 2>&1 \
    && systemctl is-active --quiet "$AGENT_SERVICE" 2>/dev/null; then
    echo "FATAL: корпоративний модуль замінюється лише при зупиненій службі $AGENT_SERVICE — зупини її або йди через maintenance-оновлення (UPGRADING.md)" >&2
    exit 1
  fi
  AGENT_USER="$AGENT_USER" H="$H" KIT="$KIT" \
    bash "$KIT/modules/telegram-corporate/install.sh"
  # Parallel sessions are as capable as the owner's: same skills, same
  # subagents, rendered copies. A trimmed worker package stops the install.
  # The agent opens its own log: a redirect opened by this root shell would write through a link planted there.
  # It drops the old report first: an install that stopped midway left it as root's file, which the agent cannot open.
  runuser -u "$AGENT_USER" -- env HOME="$H" \
    PATH="$H/.local/bin:$H/.bun/bin:/usr/local/bin:/usr/bin:/bin" \
    sh -c 'rm -f "$HOME/logs/corporate-parity.json" && "$HOME/bin/corporate-control" parity --json >"$HOME/logs/corporate-parity.json"' || {
    echo "FATAL: паралельні сесії не рівні головній — корпоративний воркер бачить не ті скіли чи субагентів, що агент (див. $H/logs/corporate-parity.json)" >&2
    exit 1
  }
fi

# BEGIN optional module root installers
# Maintenance updates files as the agent after startup. Replaying these root
# installers could replace private scripts, webhook settings and schedules.
if [ "$CLAUDE_UPDATE_MAINTENANCE" != 1 ]; then
  if [ "$MODULE_CHANNEL_PUBLISH" = 1 ]; then
    AGENT_USER="$AGENT_USER" CHANNEL_ID="$CHANNEL_ID" \
      CLAUDE_UPDATE_MAINTENANCE="$CLAUDE_UPDATE_MAINTENANCE" \
      bash "$KIT/modules/channel-publishing/install.sh"
  fi
  if [ "$AGENT_USER" != claude ] && { [ "$MODULE_INSTAGRAM_DM" = 1 ] || [ "$MODULE_YOUTUBE_COMMENTS" = 1 ]; }; then
    echo "FATAL: необов’язкові модулі встановлюються лише для основного агента (AGENT_USER=claude)" >&2
    exit 1
  fi
  if [ "$MODULE_INSTAGRAM_DM" = 1 ]; then
    OWNER_CHAT_ID="$OWNER_CHAT_ID" OWNER_NAME="$OWNER_NAME" TIMEZONE="$TIMEZONE" \
      CLAUDE_UPDATE_MAINTENANCE="$CLAUDE_UPDATE_MAINTENANCE" \
      bash "$KIT/modules/instagram-dm/install.sh"
  fi
  if [ "$MODULE_YOUTUBE_COMMENTS" = 1 ]; then
    OWNER_CHAT_ID="$OWNER_CHAT_ID" OWNER_NAME="$OWNER_NAME" TIMEZONE="$TIMEZONE" \
      CLAUDE_UPDATE_MAINTENANCE="$CLAUDE_UPDATE_MAINTENANCE" \
      bash "$KIT/modules/youtube-comments/install.sh"
  fi
fi
# END optional module root installers

# BEGIN product modules preinstall
# Owner, 07.12.2026: every module of the full kit is in place from the install, not on request («все модули, которые
# есть в полной версии кита… чтобы все устанавливалось сразу»). Asked in a company chat, which cannot set a module up,
# SDC's bot answered «модуль не встановлено» and confused the person. Each module the agent can set up with no input
# is set up here once, the agent's own way (kit-module setup, as the agent); connecting an account stays a step of the
# module's skill. channel-publishing needs the owner's channel and vault-web his site, so they still start on request.
# A module already set up (its record in ~/.claude/product/modules) or put in place by its root installer above is left
# as it is. A setup that fails is said and the install goes on: the module stays in the kit and the agent sets it up
# later from the owner's chat. Only for a new agent: Novsky stops the bot before every run of this script, and the
# setups fetch packages (the WhatsApp bridge builds with Go for minutes), so an update or a repeat run on a working
# agent sets nothing up here: a job of its own does it once the bot is back (the else branch). Novsky gives this script 30 minutes,
# so the modules get what is left of its first 25. timeout runs inside the agent's own session (runuser starts a new
# one): on expiry it ends the whole setup, downloads and builds included, killing what is still there 30 s later.
# A repeat of a first install that stopped on the way (MODULES_PENDING) sets them up as the first run would have.
if [ "${CLAUDE_UPDATE_MAINTENANCE:-0}" != 1 ] && { [ "$NEW_AGENT" = 1 ] || [ -e "$MODULES_PENDING" ]; }; then
  for preinstall_module in instagram-dm youtube-comments meta-ads personal-inbox; do
    product_has_feature "$preinstall_module" || continue
    [ -f "$KIT/modules/$preinstall_module/setup.sh" ] || continue
    [ ! -e "$H/.claude/product/modules/$preinstall_module" ] || continue
    case "$preinstall_module" in
      instagram-dm) [ "$MODULE_INSTAGRAM_DM" != 1 ] || continue ;;
      youtube-comments) [ "$MODULE_YOUTUBE_COMMENTS" != 1 ] || continue ;;
    esac
    preinstall_left=$((1500 - SECONDS))
    if [ "$preinstall_left" -lt 120 ]; then
      echo "  ⚠ модуль $preinstall_module: на встановлення не лишилося часу; агент поставить його сам: kit-module setup $preinstall_module" >&2
      continue
    fi
    echo "  модуль $preinstall_module: ставлю (обліковий запис підключається пізніше, за скілом модуля)"
    (cd / && runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" \
      timeout -k 30 "$preinstall_left" env KIT_MODULE_AFTER_UPDATE="${CLAUDE_UPDATE_MAINTENANCE:-0}" KIT_MODULE_KIT="$KIT" \
      "$KIT/assets/bin/kit-module" setup "$preinstall_module" </dev/null) \
      || echo "  ⚠ модуль $preinstall_module зараз не поставився; агент поставить його сам: kit-module setup $preinstall_module" >&2
  done
  rm -f "$MODULES_PENDING"
else
  # Owner, 10.12.2026: «все это должно ставиться сразу, а не где-то там в запасе». An agent that is updated gets the
  # same modules, and the ones it has follow the kit. Its bot is stopped while this script runs, so the setups go to a
  # job of their own: systemd starts it (nothing of this run is inherited, the installer's lock included), it waits for
  # the bot to be back and runs modules-after-update as the agent. Root-installed modules stay with their installers.
  rm -f "$MODULES_PENDING"
  after_update_modules=()
  legacy_social=0
  if [ "${CLAUDE_UPDATE_MAINTENANCE:-0}" = 1 ] && { [ "$MODULE_INSTAGRAM_DM" = 1 ] || [ "$MODULE_YOUTUBE_COMMENTS" = 1 ]; }; then
    legacy_social=1
  fi
  for preinstall_module in instagram-dm youtube-comments meta-ads personal-inbox; do
    product_has_feature "$preinstall_module" || continue
    if [ "$legacy_social" != 1 ]; then
      case "$preinstall_module" in
        instagram-dm) [ "$MODULE_INSTAGRAM_DM" != 1 ] || continue ;;
        youtube-comments) [ "$MODULE_YOUTUBE_COMMENTS" != 1 ] || continue ;;
      esac
    fi
    after_update_modules+=("$preinstall_module")
  done
  if product_has_feature channel-publishing && { [ -f "$H/.claude/product/modules/channel-publishing" ] \
    || [ -f "$H/.claude/product/modules/channel-publishing.files.json" ] \
    || { [ "${CLAUDE_UPDATE_MAINTENANCE:-0}" = 1 ] && [ "${MODULE_CHANNEL_PUBLISH:-0}" = 1 ]; }; }; then
    after_update_modules+=(channel-publishing)
  fi
  if [ "${#after_update_modules[@]}" -gt 0 ]; then
    after_update_release="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1], encoding="utf-8")).get("releaseId", ""))' \
      "$KIT/RELEASE.json" 2>/dev/null || true)"
    module_run="${NOVSKY_MODULE_UPDATE_RUN_ID:-}"
    [[ "$module_run" =~ ^[a-zA-Z0-9._-]{1,100}$ ]] || module_run="$(python3 -c 'import uuid; print(uuid.uuid4())')"
    module_report() {
      local action="$1"; shift
      (cd / && runuser -u "$AGENT_USER" -- "$KIT/assets/lib/install-env" "$H" /usr/bin/python3 \
        "$KIT/assets/lib/module_update_report.py" "$action" "$module_run" "$@" </dev/null)
    }
    echo "  модулі ${after_update_modules[*]}: перевірка після запуску, звіт ~/.claude/product/modules/update-report.json"
    systemctl stop "kit-modules-$AGENT_USER.service" >/dev/null 2>&1 || true
    # On modern hosts a linked bridge may outlive its setup. Keep its cgroup
    # until the bridge exits. A new job must not stop that healthy daemon.
    module_unit=(--unit "kit-modules-$AGENT_USER")
    manager_version="$(systemd --version 2>/dev/null | awk 'NR==1 {print $2}' || true)"
    if [[ "$manager_version" =~ ^[0-9]+$ ]] && [ "$manager_version" -ge 250 ]; then
      module_unit=(--property=ExitType=cgroup --unit "kit-modules-$AGENT_USER-$module_run")
    fi
    if ! module_report start "${after_update_release:-unknown}" "${after_update_modules[@]}"; then
      echo "  ⚠ не вдалося записати звіт про модулі, перевір права на каталог стану" >&2
    elif ! systemd-run --quiet --collect --service-type=exec "${module_unit[@]}" --uid "$AGENT_USER" \
      "$KIT/assets/lib/install-env" "$H" /usr/bin/env KIT_MODULE_RUN_ID="$module_run" KIT_MODULE_LEGACY_SOCIAL="$legacy_social" \
      "$KIT/assets/lib/modules-after-update" "$KIT" "$AGENT_SERVICE" \
      "${after_update_release:-unknown}" "${after_update_modules[@]}" </dev/null; then
      module_report abort launch || true
      echo "  ⚠ не вдалося запустити перевірку модулів" >&2
    fi
  fi
fi
# END product modules preinstall

echo "[7/7] контрольна перевірка"
if grep -lE '\{\{[A-Z_]+\}\}' "${MANAGED_RENDERED_FILES[@]}" 2>/dev/null; then
  echo "FATAL: у наведених вище файлах залишився незаповнений шаблонний маркер" >&2
  exit 1
fi

# Preserve root-owned transport and operator-policy files below the home. The
# runtime account owns only its explicit data/configuration paths.
chown "$AGENT_USER:$AGENT_USER" "$H"
for owned_path in logs bin obsidian-vault .claude backups .venvs; do
  [ ! -e "$H/$owned_path" ] || chown -R "$AGENT_USER:$AGENT_USER" "$H/$owned_path"
done
for owned_file in CLAUDE.md telegram-server-fixed.ts .agent-profile.env; do
  [ ! -e "$H/$owned_file" ] || chown -h "$AGENT_USER:$AGENT_USER" "$H/$owned_file"
done
if [ ! -d "$H/obsidian-vault/.git" ]; then
  runuser -u "$AGENT_USER" -- git -C "$H/obsidian-vault" init -q
  runuser -u "$AGENT_USER" -- git -C "$H/obsidian-vault" config user.email "${OWNER_EMAIL:-claude@localhost}"
  runuser -u "$AGENT_USER" -- git -C "$H/obsidian-vault" config user.name "${AGENT_NAME:-Claude Agent}"
  runuser -u "$AGENT_USER" -- git -C "$H/obsidian-vault" add -A
  runuser -u "$AGENT_USER" -- git -C "$H/obsidian-vault" commit -q -m "init: vault skeleton" \
    || echo "  WARN: початковий коміт сховища не створено"
fi

# A failed check says why (31.10.2026: a too-long skill description stopped a fresh install while Novsky showed an
# unrelated warning): its report goes to the errors, and the last error line names the problems.
check_report() {
  local report reason errors status=0
  errors="$(mktemp)"
  report="$(runuser -u "$AGENT_USER" -- env HOME="$H" "$@" 2>"$errors")" || status=$?
  cat "$errors" >&2
  if [ "$status" -ne 0 ]; then
    [ -z "$report" ] || printf '%s\n' "$report" >&2
    reason="$(printf '%s' "$report" | python3 -c 'import json, sys
try: problems = json.load(sys.stdin).get("errors") or []
except Exception: problems = []
lines = [line.strip() for line in open(sys.argv[1], encoding="utf-8", errors="replace") if line.strip()]
print("; ".join(map(str, problems)) or (lines[-1] if lines else "перевірка не пройшла, звіт вище"))' "$errors")"
    rm -f "$errors"
    echo "FATAL: ${1##*/}: $reason" >&2
    exit 1
  fi
  rm -f "$errors"
}
check_report "$H/bin/memory-index" index
check_report "$H/bin/memory-doctor"
if [ "${NOOMAN_LOCAL:-0}" = 1 ] && [ ! -e "$H/.claude/channels/telegram/memory-embeddings-refused" ]; then
  # The keyword fallback is appropriate at runtime. Installation must prove the index has real local vectors.
  runuser -u "$AGENT_USER" -- env HOME="$H" python3 -I -c '
import sqlite3, pathlib, sys
db = pathlib.Path.home() / ".claude/memory/index.sqlite3"
with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as conn:
    if not conn.execute("SELECT 1 FROM embeddings WHERE model=? AND length(vector)=1536 LIMIT 1", ("multilingual-e5-small-int8-v1",)).fetchone():
        sys.exit("FATAL: не вдалося підготувати пошук у пам’яті. Повтори встановлення.")
'
fi
check_report "$H/bin/skill-doctor" --root "$H/.claude/skills"
if [ "$STARTER_FOUNDATION_REQUIRED" = 1 ]; then
  # memory-index deliberately falls back to keyword search on provider errors.
  # That is useful at runtime, but a fresh Starter must have real vectors before
  # its baseline is accepted. Auth and Telegram are checked at later stages.
  runuser -u "$AGENT_USER" -- env HOME="$H" \
    "$H/bin/onboarding-status" --foundation-only --strict || {
      # OpenAI's own answer goes in the line Novsky shows: without it a student's install stopped twice on this step
      # with nothing to act on (10.12.2026). The probe asks OpenAI once per key memory-index uses, as the agent user,
      # and prints «ok» or why not; a probe that hangs or breaks leaves the plain message.
      why="$(runuser -u "$AGENT_USER" -- env HOME="$H" \
        timeout 75 python3 "$KIT/assets/lib/openai-key-probe.py" "$H/bin/memory-index" 2>/dev/null)" || why=""
      why="${why%%$'\n'*}"
      if [ "$why" = ok ]; then
        echo "FATAL: базові можливості Novsky Starter ще не готові, хоча ключ OpenAI працює: дивись повідомлення перевірки вище; повтори встановлення." >&2
      else
        echo "FATAL: базові можливості Novsky Starter ще не готові: ${why:-OpenAI не відповів на перевірку ключа}. Виправ це й повтори встановлення." >&2
      fi
      exit 1
    }
  rm -f "$H/.claude/product/starter-foundation-pending"
fi
runuser -u "$AGENT_USER" -- env HOME="$H" \
  python3 "$KIT/assets/bin/update-safety-check" accept \
  --home "$H" \
  --kit "$KIT" \
  --policy "$KIT/assets/product/managed-runtime.json" \
  --baseline "$H/.claude/product/managed-runtime-baseline.json" \
  --owner "$AGENT_USER"
render_template "$KIT/assets/templates/CLAUDE.md.template" "$MANAGED_CLAUDE" \
  --accept-baseline "$PERSONA_BASELINE_CLAUDE"
render_template "$ROLE_PROFILE" "$MANAGED_PRODUCT" \
  --accept-baseline "$PERSONA_BASELINE_PRODUCT"

echo "✅ Ядро встановлено: керовані ресурси оновлено, дані власника збережено, перевірки пройдено."
