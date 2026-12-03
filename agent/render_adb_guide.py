"""Per-package readable ADB checklist. No device access."""
import json


def render_adb_guide(manifest):
    checks='\n'.join("test \"$(sha256sum /"+path+" | cut -d ' ' -f 1)\" = '"+digest+"' || exit 1"
                     for path,digest in sorted(manifest['firmware_sha256'].items()))
    text=r'''ADB: РУЧНАЯ УСТАНОВКА И ОБНОВЛЕНИЕ
Команды выполняются из папки пакета. SERIAL — USB serial именно TBox.
При любой ошибке проверки прекратите процедуру. Команды с $PID, $(...) и
heredoc выполняются ВНУТРИ adb shell: так они одинаковы для всех ОС компьютера.

# 1. На компьютере: найти устройство и открыть shell TBox.
adb devices -l
adb -s SERIAL shell

# 2. В shell TBox: права, архитектура, штатные сервисы и совместимая прошивка.
test "$(id -u)" = 0 || exit 1
test "$(uname -m)" = armv7l || exit 1
test -f /oemapp/magic && test -f /oemapp/RpcService || exit 1
test -S /tmp/dbus-neu && test -f /tmp/mcm_service_ready.flag || exit 1
pidof magic && pidof RpcService && pidof mcm_ril_service || exit 1
readlink -f /tmp
cat /proc/mounts
# Убедитесь: /tmp находится на доступном для записи tmpfs.
@@CHECKS@@

# 3. Убедиться, что нет другого SMS-приёмника и подмены каталога.
# Другого SMS-приёмника быть не должно.
test -z "$(pidof sms_probe)" || exit 1
test ! -L /tmp/aito_sms_v2 || exit 1
if test -e /tmp/aito_sms_v2; then test -d /tmp/aito_sms_v2 || exit 1; fi
umask 077
mkdir -p /tmp/aito_sms_v2
cd /tmp/aito_sms_v2 || exit 1
test ! -e agent.next && test ! -L agent.next || exit 1
test ! -e manifest.next && test ! -L manifest.next || exit 1
test ! -e agent.prev && test ! -L agent.prev || exit 1
test ! -e manifest.prev && test ! -L manifest.prev || exit 1
exit

# 4. На компьютере: загрузить бинарник, пока не заменяя работающий агент.
adb -s SERIAL push agent /tmp/aito_sms_v2/agent.next
adb -s SERIAL shell

# 5. В shell TBox: проверить новый файл и записать служебные данные ЭТОЙ сборки.
cd /tmp/aito_sms_v2 || exit 1
test "$(sha256sum agent.next | cut -d ' ' -f 1)" = '@@SHA@@' || exit 1
cat > manifest.next <<'AITO_PACKAGE_DATA'
@@METADATA@@
AITO_PACKAGE_DATA
chmod 700 agent.next
chmod 600 manifest.next

# 6. При обновлении проверить старую сборку и остановить только её процесс.
# При первой установке блок ничего не останавливает.
# Сначала посмотрите PID; если их несколько — прекратите ручную процедуру.
pidof agent
if test -e agent; then
  test ! -L agent && test -f manifest.json && test ! -L manifest.json || exit 1
  grep -q '"owner_fingerprint": "@@OWNER@@"' manifest.json || exit 1
  OLD_SHA=$(sed -n 's/.*"sha256": "\([0-9a-f]*\)".*/\1/p' manifest.json)
  test -n "$OLD_SHA" || exit 1
  test "$(sha256sum agent | cut -d ' ' -f 1)" = "$OLD_SHA" || exit 1
  PID=$(pidof agent)
  if test -n "$PID"; then
    EXE=$(readlink /proc/$PID/exe)
    case "$EXE" in /tmp/aito_sms_v2/agent|/var/volatile/tmp/aito_sms_v2/agent) ;; *) exit 1 ;; esac
    test "$(sha256sum /proc/$PID/exe | cut -d ' ' -f 1)" = "$OLD_SHA" || exit 1
    kill -TERM "$PID"
    sleep 3
    test -z "$(pidof agent)" || exit 1
  fi
  mv agent agent.prev
  mv manifest.json manifest.prev
else
  test -z "$(pidof agent)" || exit 1
fi

# 7. Заменить и запустить. Настройки, .disabled, .sms-budget и лог не удалять.
mv agent.next agent
mv manifest.next manifest.json
nohup ./agent --run </dev/null >/dev/null 2>&1 &
sleep 3
pidof agent
# Если PID отсутствует — запуск не удался, не удаляйте agent.prev/manifest.prev.
tail -n 20 agent.log
# В ПОСЛЕДНЕМ запуске должны быть:
# started_no_install_expiry, rpc_watch_open_result=0,
# sms_reply_journal_ready=1, sms_subscribed_research_comfort_trial=1.
# После проверки запуска: через 30 секунд отправить SMS s.
# Резервные agent.prev/manifest.prev удалить только после проверки нового запуска:
# rm agent.prev manifest.prev
exit

Для обычного обновления с автоматической проверкой запуска и откатом используйте
install.py --install. Ручная последовательность НЕ делает автоматический откат.
Она не меняет OEM-файлы и не отправляет автомобильных команд.
'''
    return text.replace('@@CHECKS@@',checks).replace('@@SHA@@',manifest['sha256']).replace('@@METADATA@@',json.dumps(manifest,ensure_ascii=False,indent=2)).replace('@@OWNER@@',manifest['owner_fingerprint'])
