<p align="center"><a href="README.md">English</a> &nbsp; / &nbsp; <b>Русский</b></p>
<p align="center"><img src="source/micaform.svg" width="72" alt=""></p>
<h1 align="center">Micaform</h1>
<p align="center">Настройка мышей Logitech в Linux</p>
<p align="center">
<a href="https://github.com/pyanlab/micaform/releases/download/v0.0.1-beta.1/Micaform-0.0.1.rpm"><img src="docs/RPM.svg" alt="Скачать RPM"></a>
<a href="https://github.com/pyanlab/micaform/releases/download/v0.0.1-beta.1/micaform_0.0.1-1_all.deb"><img src="docs/DEB.svg" alt="Скачать DEB"></a>
<a href="https://github.com/pyanlab/micaform/releases/download/v0.0.1-beta.1/micaform-0.0.1-1-any.pkg.tar.zst"><img src="docs/PKG.svg" alt="Скачать PKG"></a>
</p>
<p align="center"><a href="https://github.com/pyanlab/micaform/releases/tag/v0.0.1-beta.1">Все загрузки · 0.0.1</a> &nbsp; / &nbsp; <a href="https://github.com/pyanlab/micaform/releases/download/v0.0.1-beta.1/Micaform-Arch-0.0.1.tar.gz">PKGBUILD</a> &nbsp; / &nbsp; <a href="https://github.com/pyanlab/micaform/releases/download/v0.0.1-beta.1/Micaform-0.0.1-SHA256SUMS">SHA256</a></p>

Предпросмотр английского интерфейса 0.0.2. В доступной версии 0.0.1 интерфейс на русском.

![Подсветка, кнопки и DPI на тестовом профиле G102 LIGHTSYNC](docs/demo.gif)

Micaform работает напрямую с **G102 LIGHTSYNC** через HID++. На других мышах доступные настройки зависят от модели и поддержки в ratbagd.

## Установка

Скачайте один пакет выше. В папке загрузок выполните команду для своей системы.

| Linux | Команда |
| --- | --- |
| Fedora | `sudo dnf install ./Micaform-0.0.1.rpm` |
| Debian / Ubuntu | `sudo apt install ./micaform_0.0.1-1_all.deb` |
| Arch Linux | `sudo pacman -U ./micaform-0.0.1-1-any.pkg.tar.zst` |

После первой установки переподключите USB-мышь и откройте Micaform из меню приложений. Выберите устройство, измените параметр и нажмите **Применить**. В разделе **Профили** можно вернуться к резервной копии.

<details>
<summary>Сборка из PKGBUILD на Arch Linux</summary>

Понадобятся `base-devel` и архив `Micaform-Arch-0.0.1.tar.gz` из Assets. Запускайте makepkg от обычного пользователя.

```sh
tar -xzf Micaform-Arch-0.0.1.tar.gz
cd Micaform-Arch-0.0.1
makepkg -si
```

</details>

## Что можно настроить

| Раздел | Возможности |
| --- | --- |
| [Сенсор](docs/DPI.png) | Ступени DPI, частота опроса и расчёт чувствительности по замерам двух сенсоров |
| [Кнопки](docs/Keys.png) | Переназначение доступных кнопок мыши |
| [Подсветка](docs/Light.png) | Эффекты, яркость, выбор зон и цвет для каждого DPI на G102 |
| [Профили](docs/Profiles.png) | Перенос настроек в файле `.mica` между мышами одной модели и до десяти резервных копий |
| [Настройки](docs/Settings.png) | Инспектор устройства, восстановление подсветки при входе и переключатели анимаций |

<details>
<summary>Скриншоты интерфейса с тестовым профилем G102</summary>

| Сенсор | Кнопки |
| --- | --- |
| ![Настройка DPI](docs/DPI.png) | ![Назначение кнопок](docs/Keys.png) |
| **Профили** | **Настройки** |
| ![Профили мыши](docs/Profiles.png) | ![Инспектор и настройки](docs/Settings.png) |

</details>

## Совместимость

Пакеты проверялись на Fedora 45 и в изолированных системах Debian 13, Ubuntu 24.04 и Arch Linux. На других дистрибутивах возможны отличия в зависимостях и правилах доступа к устройству.

В каталоге 104 записи с изображениями. Перечень изображений не гарантирует поддержку всех функций на каждой модели.

**Ограничение беты.** На G102 при одновременном включении трёх зон красный может выглядеть розовым. Если важен точный оттенок, сначала проверьте его на одной зоне.

Для сообщения об ошибке откройте **Issues**. Укажите модель, способ подключения, версию системы и шаги для воспроизведения. Не прикладывайте серийный номер и полный файл настроек.

## Сборка и тесты

Понадобятся Python 3.10 или новее, системные модули dbus, pyudev и PySide6 (или PyQt6), Qt 6 с поддержкой SVG, Bash, GNU tar, gzip, desktop-file-utils и зависимости для выбранного пакета. Они перечислены в [спецификации RPM](packaging/micaform.spec), [описании DEB](packaging/control) и [шаблоне PKGBUILD](packaging/pk.template).

```sh
./test.sh
python3 -EsB source/app.py
```

Первая команда выполняет проверки на имитаторах без записи на реальную мышь. Вторая открывает обычное приложение. Для прямого доступа к G102 необходимо правило udev из пакета.

Собирайте без root на соответствующей системе. Результат появится в `dist/`.

| Система | Инструменты сборки | Команда |
| --- | --- | --- |
| Fedora | rpm-build | `./package.sh rpm` |
| Debian, Ubuntu | dpkg-dev | `./package.sh deb` |
| Arch Linux | base-devel | `./package.sh arch` |

## Лицензии

Исходный код и документация Micaform распространяются по [лицензии MIT](LICENSE). Шрифт Onest распространяется по [SIL OFL 1.1](source/Onest-OFL.txt). [Сторонние материалы](packaging/NOTICE).

Micaform — независимый проект. Logitech не участвует в его разработке.
