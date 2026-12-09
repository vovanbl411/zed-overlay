# Автоматизация и восстановление

[English](AUTOMATION.en.md) | Русский

## Путь релиза

```text
release-watcher.yml: Discover
    └── release-update.yml: Prepare → artifact → Publish
          └── crates release → Draft PR → CI → решение владельца
```

[Release watcher](../.github/workflows/release-watcher.yml) запускается ежедневно
в 06:17 UTC и вручную через Actions. [Release update](../.github/workflows/release-update.yml)
также принимает точный стабильный тег вручную. Jobs работают на Ubuntu 26.04.

Discover ([watch_release.py](../scripts/watch_release.py)) выбирает численно
новейший стабильный upstream release, исключая draft и prerelease, разрешает
тег до commit SHA и сравнивает его с версиями оверлея. При наличии открытого
конфликтующего automation PR новое обновление не запускается. Закрытые PR
не препятствуют обнаружению.

Prepare ([prepare_release.py](../scripts/prepare_release.py)) готовит кандидата
в изолированной копии точной ревизии workflow. Копирует текущий ebuild и patch,
удаляет более старую пару, оставляет текущую как fallback. Не изменяет исходный
checkout или удалённый репозиторий.

[Publish](../scripts/publish_release.py) проверяет передачу кандидата, его базу,
Git tree, происхождение источника и удалённое состояние. Сначала публикует
или подтверждает ранее опубликованный crates release, проверяет публичные
distfiles, затем создаёт отдельную ветку `automation/zed-vX.Y.Z` и Draft PR
в `main`. Повторное использование ветки допускается только при точном
совпадении дерева и родительского коммита.

## Подготовка crates и Manifest

Zed использует значительный набор registry и Git crates. Чтобы не зависеть от
задержек gentoo-crate-dist, архивы размещаются в releases этого оверлея:

- тег `crates-vX.Y.Z`;
- `zed-X.Y.Z-overlay-crates.tar.xz`;
- `zed-X.Y.Z-overlay-crates.json` — происхождение, commit, SHA256 исходников,
  Cargo.lock и архива, Git crates, лицензии и версия генератора.

[Непосредственная подготовка](../scripts/ci/independent-crates.sh) сверяет
скачанный upstream archive с Git tree, использует pycargoebuild 0.17.2 с
`--inplace --no-manifest` и `--write-crate-tarball` для нового архива либо
`--use-crate-tarball` для уже опубликованного и проверенного архива.
Режим reuse не должен повторно упаковывать registry crates; генератор всё равно
может загружать зависимости для метаданных. JSON предыдущего генератора 0.16.0
поддерживается. Изменения лицензий проверяет владелец при review.

В обоих режимах, generation и reuse, до генерации Manifest полный набор
файлов registry-архива, их SHA-256 и права доступа сверяются с локальными
`.crate`, независимо проверенными по Cargo.lock. Опубликованные assets не
перезаписываются. Обработка Git crates не меняется.

Штатный `pkgdev manifest` использует локальный distdir до публикации архива.
Сохраняются записи fallback и общих distfiles; устаревшие записи удаляются.
Собственные проверки остаются для связи архива с источником и Cargo.lock,
соответствия Git crates, миграции URL локальных подстановок, WebRTC и
применимости Wayland-only patch. Offline workaround остаётся необходимым
для Zed: на 1.31.0 штатная конфигурация cargo.eclass без него не разрешила
async-process в offline-режиме.

Prepare использует закреплённые версии pkgcore 0.12.51, pkgdev 0.2.19,
pkgcheck 0.10.49 и Gentoo container images из workflow. Portage resolver
проверяет обе сохраняемые версии на amd64 без сети и установки.
Полную сборку эта проверка не заменяет.

## Ручной запуск и приёмка

В Actions выберите **Release watcher** на `main` для поиска обновления или
**Release update** для конкретного более нового стабильного тега.
`dry_run=true` — только preview; он не генерирует crates archive,
не выполняет полный Prepare и не публикует кандидата.
Обычный запуск (`dry_run=false`) на feature branch может выполнять Prepare,
но Publish запрещён. На `main` обычный запуск может публиковать архив и Draft PR.

При успешном обновлении проверьте upstream commit, изменения ebuild/patch,
лицензии, Manifest, fallback, публичные distfiles и CI созданного PR.
В Gentoo соберите пакет и проверьте динамические зависимости через
`scanelf` и `lddtree`, затем запустите Zed в Wayland с unset DISPLAY.
Только владелец принимает PR. Сборка и runtime arm64 не подтверждены.

## Восстановление

Сначала определите последний успешный job/step в Actions и проверьте
соответствующие release, tag, branch и PR. Логи Prepare сохраняются
в `zed-validation-<run>-<attempt>` на 7 дней, handoff
`release-handoff-<run>-<attempt>` — на 30 дней.

| Состояние | Действие |
| --- | --- |
| Discover/Prepare failed | Исправить конкретную причину, повторить запуск на актуальной базе. |
| Cargo snapshot, WebRTC или patch drift | Проверить upstream и адаптировать метаданные или patch; Wayland-only policy не ослаблять. |
| Неполный draft crates release или конфликтующий tag | Владелец проверяет состояние и происхождение assets, разрешает конфликт вручную. Не перезаписывать существующие assets. |
| Published crates release, PR отсутствует | Проверить публичные файлы и актуальность базы; повторный запуск может переиспользовать проверенный архив. |
| Ветка существует без PR | Publish повторно использует её только при точном дереве и родительском SHA; иначе требуется решение владельца. |
| Открытый automation PR | Проверить существующий PR; новый watcher не создаёт дубликат. |
| main изменился | Не публиковать устаревший кандидат; подготовить его заново. |

Ранее опубликованные crates releases не удаляются при ротации ebuild. Не
запускайте слепой force-push, удаление тегов или замену assets для обхода
ошибки. См. также [CI и модель безопасности](CI_AND_SECURITY.md).
