<p align="center"><b>English</b> &nbsp; / &nbsp; <a href="README.ru.md">Русский</a></p>
<p align="center"><img src="source/micaform.svg" width="72" alt=""></p>
<h1 align="center">Micaform</h1>
<p align="center">Configure Logitech mice on Linux</p>
<p align="center">
<a href="https://github.com/pyanlab/micaform/releases/download/v0.0.1-beta.1/Micaform-0.0.1.rpm"><img src="docs/RPM.svg" alt="Download RPM"></a>
<a href="https://github.com/pyanlab/micaform/releases/download/v0.0.1-beta.1/micaform_0.0.1-1_all.deb"><img src="docs/DEB.svg" alt="Download DEB"></a>
<a href="https://github.com/pyanlab/micaform/releases/download/v0.0.1-beta.1/micaform-0.0.1-1-any.pkg.tar.zst"><img src="docs/PKG.svg" alt="Download PKG"></a>
</p>
<p align="center"><a href="https://github.com/pyanlab/micaform/releases/tag/v0.0.1-beta.1">All downloads · 0.0.1</a> &nbsp; / &nbsp; <a href="https://github.com/pyanlab/micaform/releases/download/v0.0.1-beta.1/Micaform-Arch-0.0.1.tar.gz">PKGBUILD</a> &nbsp; / &nbsp; <a href="https://github.com/pyanlab/micaform/releases/download/v0.0.1-beta.1/Micaform-0.0.1-SHA256SUMS">SHA256</a></p>

Preview of the English interface in 0.0.2. The public 0.0.1 build is in Russian.

![Lighting, button mapping and DPI on a simulated G102 LIGHTSYNC](docs/demo.gif)

Micaform talks directly to the **G102 LIGHTSYNC** over HID++. For other Logitech mice, available controls depend on the device and its support in ratbagd.

## Install

Download one package above. Run the matching command from your downloads folder.

| Linux | Command |
| --- | --- |
| Fedora | `sudo dnf install ./Micaform-0.0.1.rpm` |
| Debian / Ubuntu | `sudo apt install ./micaform_0.0.1-1_all.deb` |
| Arch Linux | `sudo pacman -U ./micaform-0.0.1-1-any.pkg.tar.zst` |

After the first installation, reconnect your USB mouse and open Micaform from the applications menu. Select a device, change a setting and click **Apply** (Применить). To undo a change, open **Profiles** (Профили) and select a backup.

<details>
<summary>Build from the Arch PKGBUILD</summary>

Install `base-devel`, download the PKGBUILD archive above and run these commands as a regular user.

```sh
tar -xzf Micaform-Arch-0.0.1.tar.gz
cd Micaform-Arch-0.0.1
makepkg -si
```

</details>

## Controls

| Panel | What you can do |
| --- | --- |
| [Sensor](docs/DPI.png) | Set DPI stages and polling rate. Match sensitivity using measurements from two sensors. |
| [Buttons](docs/Keys.png) | Remap supported buttons while retaining a left click. |
| [Lighting](docs/Light.png) | Set brightness, effects and individual zones. On G102, assign colors to DPI stages. |
| [Profiles](docs/Profiles.png) | Share a `.mica` file with another mouse of the same model. Keep up to ten backups per device. |
| [Settings](docs/Settings.png) | Inspect device capabilities, restore lighting at login and toggle animations. |

## Compatibility

Packages were checked on Fedora 45 and in isolated Debian 13, Ubuntu 24.04 and Arch Linux environments. The demo uses a simulated G102. The catalog contains 104 device previews. Hardware support varies by model.

**Known issue.** Red can look pink on a G102 when all three lighting zones are active. A USB request for lighting capabilities can also time out.

[Report an issue](https://github.com/pyanlab/micaform/issues/new/choose) with your mouse model, connection type, Linux distribution and steps to reproduce. Leave out serial numbers and personal configuration files.

## Build and test

Use Python 3.10+, dbus, pyudev, PySide6 or PyQt6, Qt 6 SVG support, Bash, GNU tar, gzip and desktop-file-utils. See the [RPM spec](packaging/micaform.spec), [Debian control file](packaging/control) or [PKGBUILD template](packaging/pk.template) for distribution dependencies.

```sh
./test.sh
python3 -EsB source/app.py
```

The tests use simulated devices. The second command opens the application. Direct G102 access requires the packaged [udev rule](packaging/69-nexus-mouse.rules). Run the interface as a regular user.

| System | Build tool | Command |
| --- | --- | --- |
| Fedora | rpm-build | `./package.sh rpm` |
| Debian / Ubuntu | dpkg-dev | `./package.sh deb` |
| Arch Linux | base-devel | `./package.sh arch` |

Build on the target distribution. Packages appear in `dist/`.

## License

[MIT](LICENSE) for code and documentation · [Onest, SIL OFL 1.1](source/Onest-OFL.txt) · [Third-party notices](packaging/NOTICE)

Micaform is an independent project unaffiliated with Logitech.
