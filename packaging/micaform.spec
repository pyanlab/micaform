Name: micaform
Version: 0.0.1
Epoch: 1
Release: 1%{?dist}
Summary: Micaform for Logitech mice
License: MIT AND OFL-1.1 AND LicenseRef-ThirdParty-Assets
Packager: pyan404
BuildArch: noarch
Requires: python3, python3-pyside6, python3-dbus, python3-pyudev, libratbag-ratbagd
Requires: google-noto-sans-fonts, qt6-qtsvg, systemd-udev, systemd
Provides: nexus-mouse = %{epoch}:%{version}-%{release}
Obsoletes: nexus-mouse < 2.6.0
Source0: micaform-%{version}.tar.gz

%description
Independent Qt desktop application with profile sharing, backup, LIGHTSYNC
and DPI settings for Logitech mice.

%prep
%setup -q

%check
python3 -EsB check.py

%install
./install.sh %{buildroot}

%post
/usr/bin/udevadm control --reload-rules >/dev/null 2>&1 || :
/usr/bin/udevadm trigger --action=change --subsystem-match=hidraw --property-match=ID_MODEL_ID=c092 >/dev/null 2>&1 || :

%postun
/usr/bin/udevadm control --reload-rules >/dev/null 2>&1 || :

%files
%{_bindir}/micaform
%{_bindir}/nexus-mouse
%{_datadir}/micaform/
%{_datadir}/icons/hicolor/scalable/apps/micaform.svg
%{_datadir}/applications/micaform.desktop
%{_udevrulesdir}/69-nexus-mouse.rules
/usr/lib/systemd/user/nexus-mouse-rgb.service
%{_datadir}/licenses/micaform/
%{_datadir}/doc/micaform/

%changelog
* Mon Dec 28 2026 pyan404 - 1:0.0.1-1
- Start public version numbering with the Winter Beta.
