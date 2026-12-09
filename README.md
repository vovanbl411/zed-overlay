# zed-overlay

[English](README.en.md) | Русский

`zed-overlay` — оверлей Gentoo для нативной сборки Zed через Portage. Ebuild
основан на официальном ebuild Gentoo и адаптирован для Wayland-only сборки.

## Структура репозитория

```text
app-editors/zed/
contrib/portage/repo.postsync.d/50-zed-overlay-cache
metadata/layout.conf
profiles/repo_name
```

Репозиторий использует `masters = gentoo` и тонкие манифесты. Сгенерированный
каталог `metadata/md5-cache/` не хранится в Git.

## Подключение оверлея к Portage

Создайте `/etc/portage/repos.conf/zed-overlay.conf`:

```ini
[zed-overlay]
location = /var/db/repos/zed-overlay
sync-type = git
sync-uri = https://github.com/vovanbl411/zed-overlay.git
auto-sync = yes
sync-hooks-only-on-change = yes
```

Post-sync hook необязателен. Чтобы установить его один раз, выполните:

```sh
sudo install -Dm755 \
  /var/db/repos/zed-overlay/contrib/portage/repo.postsync.d/50-zed-overlay-cache \
  /etc/portage/repo.postsync.d/50-zed-overlay-cache
```

После установки Portage запускает hook после синхронизации `zed-overlay` и
обновляет внешний кеш метаданных командой:

```sh
egencache --repo=zed-overlay --update --external-cache-only
```

Каталог `metadata/md5-cache/` при этом не записывается в рабочую копию Git. Для
дальнейших обновлений оверлея используйте обычный `emerge --sync`.

В ebuild указан testing keyword `~amd64`. Если у вас стабильная система amd64,
добавьте строку в `/etc/portage/package.accept_keywords` или в отдельный файл
внутри этого каталога:

```text
app-editors/zed::zed-overlay ~amd64
```

Если система уже принимает `~amd64`, эта запись не нужна.

Для первоначальной установки укажите пакет без привязки к версии, чтобы Portage
добавил Zed в набор `@world`:

```sh
sudo emerge -av app-editors/zed::zed-overlay
```

Для обычного обновления:

```sh
sudo emerge --sync
emerge -pvuDN @world
sudo emerge -avuDN @world
```

## Версии и откат

Оверлей хранит два стабильных релиза Zed: текущий и предыдущий. При принятии
нового релиза удаляются устаревшие ebuild, соответствующий Wayland-only patch
и больше не используемые записи Manifest. Ранее опубликованные crates archives
не удаляются. Версии определяются по числовому порядку стабильных тегов upstream.

Для отката выберите предыдущую версию из `app-editors/zed/` и сначала
проверьте план установки (пример для 1.30.2):

```sh
emerge -pv --oneshot '=app-editors/zed-1.30.2::zed-overlay'
sudo emerge -av --oneshot '=app-editors/zed-1.30.2::zed-overlay'
```

`--oneshot` сохраняет существующую запись в world. Без маскирования более новой
версии следующее обновление может снова её установить.

## Область применения и проверки

Патч убирает X11 из production features Zed и отключает локальный захват экрана
в Linux. Не включайте `scap/wayland` без отдельного решения, учитывающего цепочку
зависимостей PipeWire/scap. Сборка использует собственные crates archives
оверлея и локальные подстановки Git-зависимостей для offline Cargo.

Обычный CI проверяет политику оверлея, синтаксис shell и unit-тесты.
Подготовка релиза дополнительно проверяет источники, Manifest, метаданные Gentoo,
Cargo.lock, WebRTC, разрешение зависимостей Portage и применимость патча.
Полная сборка и runtime-проверка выполняются владельцем вручную.
Версия 1.21.0 — исторически подтверждённая runtime-база на amd64; это не
утверждение о проверке новых версий. Сборка и запуск на arm64 не подтверждены,
хотя ebuild имеет keyword `~arm64`.

## Автоматизация

Локальная адаптация [Gentoo Overlay Standard v0.5](https://github.com/vovanbl411/gentoo-overlay-standard/blob/5a471980b05a351bf57b7b60e6ebf0b2a8aa46c8/STANDARD.md):
Discover → Prepare → Publish → Draft PR → CI → решение владельца.
Автоматического merge нет. Подготовка работает с read-only правами,
а публикация разрешена только из доверенного workflow на `main`.

- [Автоматизация и восстановление](docs/AUTOMATION.md).
- [CI и модель безопасности](docs/CI_AND_SECURITY.md).

## Инженерный справочник

[Zed Overlay — Under the Hood](docs/index.md) описывает историческую архитектуру автоматизации
на примере обновления Zed с 1.27.0 до 1.28.1. Первая глава знакомит с release
watcher и содержит учебный симулятор. Справочник фиксирует архитектуру до
перехода на v0.5; он не является инструкцией по текущему сопровождению.

Для локального просмотра с [mise](https://mise.jdx.dev/) выполните из корня
репозитория:

```sh
mise trust
mise install
mise run docs:preview
```

Откройте [http://127.0.0.1:4000/zed-overlay/](http://127.0.0.1:4000/zed-overlay/).
Jekyll пересобирает сайт при правках в `docs/`. Команда `mise run docs:build`
собирает сайт в `_site/` без запуска сервера.

Для ручного запуска с Ruby, Jekyll 3.10 и Python 3 выполните:

```sh
preview_dir="$(mktemp -d)"
jekyll build --safe --source docs --destination "$preview_dir/zed-overlay"
python3 -m http.server 4000 --bind 127.0.0.1 --directory "$preview_dir"
```

При таком запуске используйте тот же адрес. После правок повторите команду
`jekyll build`.

Фрагменты GitHub Actions с выражениями вида `${{ github.sha }}` в Markdown
справочника оборачивайте целиком, вместе с ограждением блока кода, в пару
`{% raw %}` и `{% endraw %}`. Так Jekyll сохранит выражения при обработке Liquid.
