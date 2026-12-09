# CI и модель безопасности

[English](CI_AND_SECURITY.en.md) | Русский

## Обычный CI

[CI](../.github/workflows/ci.yml) запускается на pull request и push в `main`.
Job `Overlay policy` работает на Ubuntu 26.04 с `contents: read`, выполняет
overlay policy (включая retention и Wayland-only), синтаксис shell и unittest.
Проверки можно выполнить локально из корня репозитория без root:

```sh
python3 scripts/overlay_policy.py
for script in scripts/ci/*.sh; do bash -n "$script" || exit; done
python3 -m unittest discover -s tests -v
git diff --check
```

Обычный CI не собирает Zed и не проверяет runtime. Подготовка релиза отдельно
проверяет upstream source, crates, Manifest, pkgcheck, Portage resolver,
Cargo snapshot, WebRTC и patch dry-run.

## Permissions и граница artifact

Discover и Prepare получают read-only token. Checkout выполняется с
`persist-credentials: false`; Docker resolver без сети. Actions закреплены
полными SHA. Write permissions ограничены Publish (вызывающий reusable
workflow также предоставляет необходимый верхний предел прав).
`dry_run` не выполняет удалённых записей.

Prepare передаёт четыре файла: `release.json`, `candidate.patch`, crates archive
и JSON его метаданных. Handoff связывает SHA базы, Git tree, run, attempt,
upstream tag/commit, режим архива и SHA256 metadata.
Publish разрешён только для доверенного репозитория, ref `main`, workflow и
события; проверяет успешный Prepare, artifact ID, digest, run/attempt,
состав и типы файлов, допустимый staged diff, Manifest и crates identity.
Публикация останавливается при конфликтующей ветке, PR или устаревшей базе.

Crates release публикуется до ветки/PR. Существующие assets не заменяются.
До открытия Draft PR проверяется публичная доступность с ожидаемыми хешами.
Восстановление после частичной публикации описано в [AUTOMATION.md](AUTOMATION.md).

## Настройки GitHub и приёмка

Сохраняйте защиту `main`: PR обязателен, удаление и force-push запрещены,
обязательный check `Overlay policy` должен успешно завершаться на актуальной
ревизии, обходы не должны позволять неконтролируемый merge.
Для персонального репозитория допускается 0 required approvals, если решение
о merge остаётся за владельцем. Auto-merge не включать.

В Settings → Actions → General проверьте право Actions создавать PR.
При создании Draft PR через встроенный `GITHUB_TOKEN` отдельно подтвердите,
что обязательный CI действительно запускается (в том числе если GitHub требует
одобрить запуск). Отсутствие результата CI не считается успехом.
Настройки ruleset, permissions и фактическое поведение PR CI нельзя установить
по одним файлам репозитория.

Dependabot еженедельно предлагает обновления закреплённых Actions.
Secret Scanning и Push Protection — рекомендуемые настройки, их состояние
проверяется владельцем. Обычный CI не получает repository secrets.

## Границы проверки

Portage preview и dry-run патча не доказывают успешность полной сборки,
offline compilation или runtime. Для принятия нового релиза владелец проверяет
diff, точный commit, обязательный CI, полную сборку, отсутствие нежелательной
X11 linkage и нативный Wayland startup. arm64 остаётся непроверенным.

Для локальной диагностики Portage сохранена историческая заметка ниже.
Генерация Manifest в автоматизации v0.5 использует pkgdev, а не ebuild manifest.

## Локальная диагностика `ebuild manifest`

Если локальный `ebuild <candidate>.ebuild manifest` завершается с кодом `1` до обычного вывода Portage, сначала проверьте локальные хуки Portage (`/etc/portage/bashrc` и назначенные через `package.env` окружения), прежде чем изменять ebuild или release automation.

На одном из рабочих Gentoo-хостов package-specific scheduling hook задавал `PORTAGE_SCHEDULING_COMMAND` через `taskset`. Команда выполнялась из `/etc/portage/bashrc` для `${BASHPID}` и завершалась с ошибкой внутри Portage build environment с включённым `pid-sandbox`. Сам ebuild и генерация Manifest при этом были исправны.

Для изоляции такой локальной настройки можно выполнить:

```sh
doas env PORTAGE_SCHEDULING_COMMAND= \
    ebuild zed-<version>.ebuild manifest
```

Если после очистки переменной Manifest успешно генерируется, проблема относится к локальной scheduling-конфигурации Portage, а не к release candidate. Для диагностики полезен подробный запуск:

```sh
doas ebuild --debug --force zed-<version>.ebuild manifest
```

Custom scheduling hooks не являются требованием `zed-overlay`; CI выполняет проверку candidate в чистом закреплённом Gentoo container environment.
