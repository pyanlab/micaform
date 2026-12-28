#!/bin/sh
set -eu
dest=${1:?Pass a staging directory}
[ "$dest" != / ] || exit 1
install -d "$dest/usr"
cp -R usr/. "$dest/usr/"
install -Dm644 LICENSE "$dest/usr/share/licenses/micaform/LICENSE"
install -Dm644 NOTICE "$dest/usr/share/licenses/micaform/NOTICE"
install -Dm644 README.ru "$dest/usr/share/doc/micaform/README.ru"
