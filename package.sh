#!/usr/bin/env bash
# Build the native package on the target distribution, without root.
set -euo pipefail
umask 022
cd "$(dirname "$0")"
version=$(awk '$1=="Version:" {print $2}' packaging/micaform.spec)
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
epoch=$(awk '$1=="Epoch:" {print $2}' packaging/micaform.spec)
[[ "$epoch" =~ ^[0-9]+$ ]]
grep -Fxq "Version: $epoch:$version-1" packaging/control
grep -Fxq "epoch=$epoch" packaging/pk.template
grep -Fq "Micaform  $version " source/app.py
grep -Fxq "pkgver=$version" packaging/pk.template
case "${1:-}" in
  rpm|deb|arch|source) target=$1 ;;
  *) echo "Usage: $0 rpm|deb|arch|source" >&2; exit 2 ;;
esac
out=$PWD/dist
mkdir -p "$out"
tmp=$(mktemp -d "$out/.stage.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
base="micaform-$version"
s="$tmp/$base"
u="$s/usr"
app="$u/share/micaform"
mkdir -p "$app/photos25"
install -m644 LICENSE packaging/{README.ru,NOTICE,check.py} "$s/"
install -m755 packaging/install.sh "$s/"
install -m644 source/{app.py,i18n.py,en.json,hardware.py,profiles.py,restore.py,Onest-*.ttf,Onest-OFL.txt,g305.png,g502.png,mouse.png,hat.svg,micaform.svg,models.json} "$app/"
install -m644 source/photos25/*.png "$app/photos25/"
install -Dm755 packaging/launcher "$u/bin/micaform"
ln -s micaform "$u/bin/nexus-mouse"
install -Dm644 packaging/nexus-mouse-rgb.service "$u/lib/systemd/user/nexus-mouse-rgb.service"
install -Dm644 packaging/69-nexus-mouse.rules "$u/lib/udev/rules.d/69-nexus-mouse.rules"
install -Dm644 packaging/micaform.desktop "$u/share/applications/micaform.desktop"
install -Dm644 source/micaform.svg "$u/share/icons/hicolor/scalable/apps/micaform.svg"
desktop-file-validate "$u/share/applications/micaform.desktop"
python3 -EsB "$s/check.py"
archive="$tmp/$base.tar.gz"
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime="@${SOURCE_DATE_EPOCH:-1798416000}" -C "$tmp" -cf - "$base" | gzip -n -1 > "$archive"
case "$target" in
  source) cp "$archive" "$out/" ;;
  rpm)
    rpmbuild -bb --define "_topdir $tmp/rpm" --define "_sourcedir $tmp" --define "_buildhost localhost" packaging/micaform.spec
    cp "$tmp"/rpm/RPMS/noarch/micaform-"$version"-1*.rpm "$out/Micaform-$version.rpm"
    ;;
  deb)
    root="$tmp/deb"
    (cd "$s"; ./install.sh "$root")
    mkdir -p "$root/DEBIAN"
    cp packaging/control "$root/DEBIAN/control"
    echo "Installed-Size: $(du -sk "$root/usr"|cut -f1)" >> "$root/DEBIAN/control"
    install -m755 packaging/postinst packaging/postrm "$root/DEBIAN/"
    cat packaging/NOTICE LICENSE source/Onest-OFL.txt > "$root/usr/share/doc/micaform/copyright"
    (cd "$root"; find usr -type f -print0 | LC_ALL=C sort -z | xargs -0 md5sum >DEBIAN/md5sums)
    dpkg-deb -Zxz -z1 --root-owner-group -b "$root" "$out/micaform_${version}-1_all.deb"
    ;;
  arch)
    kit="Micaform-Arch-$version"
    mkdir "$tmp/$kit"
    mv "$archive" "$tmp/$kit/"
    hash=$(sha256sum "$tmp/$kit/$base.tar.gz"|cut -d' ' -f1)
    sed "s/HASH/$hash/" packaging/pk.template > "$tmp/$kit/PKGBUILD"
    echo 'Установите base-devel и зависимости из PKGBUILD. Выполните makepkg -si без sudo.' > "$tmp/$kit/README.txt"
    (cd "$tmp/$kit"; makepkg --printsrcinfo >.SRCINFO; PACKAGER="${PACKAGER:-pyan404 <micaform@localhost.invalid>}" PKGDEST="$out" PKGEXT='.pkg.tar.zst' makepkg -Cf --noconfirm)
    # Keep epoch in package metadata and omit the colon from download names.
    if [[ -f "$out/micaform-$epoch:$version-1-any.pkg.tar.zst" ]]; then
      mv "$out/micaform-$epoch:$version-1-any.pkg.tar.zst" "$out/micaform-$version-1-any.pkg.tar.zst"
    fi
    test -f "$out/micaform-$version-1-any.pkg.tar.zst"
    tar --owner=0 --group=0 --numeric-owner -C "$tmp" -cf - "$kit"/{.SRCINFO,PKGBUILD,README.txt,"$base.tar.gz"} | gzip -n -1 > "$out/$kit.tar.gz"
    ;;
esac
