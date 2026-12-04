#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Build hindsight_<version>-1_all.deb from the source tree. Needs dpkg-deb
# (Debian: dpkg; NixOS: `nix shell nixpkgs#dpkg`).
#
#   packaging/debian/build-deb.sh [output dir]
#
# Set DEBFULLNAME and DEBEMAIL to put your name in the Maintainer field, and
# HINDSIGHT_VERSION to build a version other than pyproject.toml's (releases).
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
out=${1:-$root/dist}
version=${HINDSIGHT_VERSION:-$(sed -n 's/^version = "\(.*\)"/\1/p' "$root/pyproject.toml" | head -n1)}
case $version in
    [0-9]*.[0-9]*.[0-9]*) ;;
    *) echo "build-deb.sh: bad version '$version' (want X.Y.Z)" >&2; exit 1 ;;
esac
revision=1
maintainer="${DEBFULLNAME:-audixdev} <${DEBEMAIL:-audixdev@users.noreply.github.com}>"

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
pkg="$stage/hindsight"

# Python package (Debian's system Python finds it in dist-packages)
mkdir -p "$pkg/usr/lib/python3/dist-packages"
cp -r "$root/src/hindsight" "$pkg/usr/lib/python3/dist-packages/"
find "$pkg" -name __pycache__ -type d -prune -exec rm -rf {} +
sed -i "s/^__version__ = .*/__version__ = \"$version\"/" "$pkg/usr/lib/python3/dist-packages/hindsight/__init__.py"

# Launcher
mkdir -p "$pkg/usr/bin"
cat > "$pkg/usr/bin/hindsight" <<'EOF'
#!/usr/bin/python3
import sys

from hindsight.cli import main

sys.exit(main())
EOF
chmod 755 "$pkg/usr/bin/hindsight"

# Brand assets read at runtime (tray icons, fonts, sounds), desktop integration
mkdir -p "$pkg/usr/share/hindsight/brand"
cp -r "$root/assets/brand/svg" "$root/assets/brand/png" "$root/assets/brand/fonts" \
      "$root/assets/brand/sounds" "$root/assets/brand/tokens.json" "$pkg/usr/share/hindsight/brand/"
install -Dm644 "$root/data/io.github.audixdev.Hindsight.desktop" \
    "$pkg/usr/share/applications/io.github.audixdev.Hindsight.desktop"
install -Dm644 "$root/data/io.github.audixdev.Hindsight.metainfo.xml" \
    "$pkg/usr/share/metainfo/io.github.audixdev.Hindsight.metainfo.xml"
# Inter comes from Debian's fonts-inter (a dependency) instead of a second copy;
# Qt finds it by name through fontconfig.
rm -f "$pkg"/usr/share/hindsight/brand/fonts/Inter-*
mkdir -p "$pkg/usr/share/icons"
cp -r "$root/assets/brand/png/app-icon/hicolor" "$pkg/usr/share/icons/"
install -Dm644 "$root/assets/brand/svg/app-icon/hindsight.svg" \
    "$pkg/usr/share/icons/hicolor/scalable/apps/hindsight.svg"

# Manual page and lintian overrides
install -Dm644 "$here/hindsight.1" "$pkg/usr/share/man/man1/hindsight.1"
gzip -9n "$pkg/usr/share/man/man1/hindsight.1"
install -Dm644 "$here/lintian-overrides" "$pkg/usr/share/lintian/overrides/hindsight"

# Documentation
doc="$pkg/usr/share/doc/hindsight"
mkdir -p "$doc"
cp "$here/copyright" "$doc/copyright"
{
    echo "hindsight ($version-$revision) unstable; urgency=medium"
    echo
    echo "  * Release $version."
    echo
    echo " -- $maintainer  $(date -R -u -d @"${SOURCE_DATE_EPOCH:-$(date +%s)}")"
} | gzip -9n > "$doc/changelog.Debian.gz"

# Permissions dpkg and lintian expect
find "$pkg" -type d -exec chmod 755 {} +
find "$pkg" -type f -exec chmod 644 {} +
chmod 755 "$pkg/usr/bin/hindsight"

mkdir -p "$pkg/DEBIAN"
installed_kb=$(du -sk --exclude=DEBIAN "$pkg" | cut -f1)
sed -e "s/@VERSION@/$version-$revision/" \
    -e "s/@MAINTAINER@/$maintainer/" \
    -e "s/@INSTALLED_SIZE@/$installed_kb/" \
    "$here/control.in" > "$pkg/DEBIAN/control"

mkdir -p "$out"
deb="$out/hindsight_${version}-${revision}_all.deb"
dpkg-deb --root-owner-group -Zxz --build "$pkg" "$deb" >/dev/null
echo "$deb"
