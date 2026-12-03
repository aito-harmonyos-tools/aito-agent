# AITO SMS Agent

![Климат по SMS на AITO M5](agent/assets/aito_agent.jpg)

Подключите автомобиль по USB к компьютеру, включите ADB на TBox и выполните одну команду.

**macOS / Linux** — в терминале:

```sh
(f=$(mktemp) && trap 'rm -f "$f"' EXIT && curl -fsSL --retry 2 https://raw.githubusercontent.com/aito-harmonyos-tools/aito-agent/852b6019f449f2a4f27f077668e2e1dc65fee5a7/agent/bootstrap.sh -o "$f" && sh "$f")
```

**Windows** — в PowerShell:

```powershell
$f = Join-Path $env:TEMP ("aito-" + [guid]::NewGuid() + ".ps1"); try { Invoke-WebRequest -UseBasicParsing -ErrorAction Stop https://raw.githubusercontent.com/aito-harmonyos-tools/aito-agent/852b6019f449f2a4f27f077668e2e1dc65fee5a7/agent/bootstrap.ps1 -OutFile $f; powershell.exe -NoProfile -ExecutionPolicy Bypass -File $f } finally { Remove-Item $f -ErrorAction SilentlyContinue }
```

Установщик подготовит инструменты, проверит автомобиль и предложит доступный режим. Запись начнётся только после вашего подтверждения. После установки отправьте `s` на SIM-карту автомобиля с привязанного номера.

### SMS-команды

Можно писать строчными буквами. Дождитесь ответа перед следующей SMS.

| SMS | Действие |
| --- | --- |
| `s` | Статус автомобиля |
| `ac24` / `off` | Включить климат / выключить удалённый климат. Температура от 17,5 до 32,5 °C с шагом 0,5, например `ac22.5` |
| `h1`, `h2`, `h3` / `h0` | Подогрев обоих передних сидений, уровень 1–3 / выключить |
| `df` / `df0` | Включить / выключить обдув лобового стекла |
| `cp` | Открыть лючок зарядки |
| `flash` / `find` | Мигнуть огнями / поиск автомобиля (возможен звуковой сигнал, поиск на автомобиле ещё не проверяли) |
| `test` | Диагностика при включённом удалённом климате: последовательно выполняет `h1 h2 h3 h0 df df0`. Перед стартом подогрев, вентиляция сидений и обдув стекла должны быть выключены. |
| `dis` / `ena` / `del` | Отключить управление / разрешить управление / удалить агент |

**Комбинации в одной SMS** — разделяйте действия пробелом.

- `ac24 h2 df` — климат на 24 °C, подогрев сидений на уровне 2 и обдув лобового.
- `ac22 h1` — климат на 22 °C и слабый подогрев сидений.
- `h0 df0` — выключить подогрев и обдув при работающем климате.
