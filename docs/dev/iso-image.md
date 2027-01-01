# Our own ISO image (plan)

**Status: a plan. Nothing here has been built or tested yet.** The goal is
an image that installs Debian, LinuxCNC and the Lyemna Controller, and
nothing else an operator doesn't need.

## The approach

Build on Debian with **live-build**, as the LinuxCNC project does for its
own ISO ([linuxcnc-live-build](https://github.com/LinuxCNC/linuxcnc-live-build)).
Don't unpack the finished LinuxCNC ISO and delete things from it: that
can't be repeated reliably, and packages left behind get no clear owner.
With live-build the image is a few text files in git: a list of packages,
our files, and a few scripts.

"Removing what we don't need" then means **not listing it**. Start from a
minimal Debian and add:

| Needed | Packages |
|---|---|
| Realtime kernel and firmware | `linux-image-rt-amd64`, `firmware-linux-free`, network and graphics firmware from `non-free-firmware` |
| LinuxCNC | `linuxcnc-uspace` |
| The controller | the list in `install.sh`, and `git` |
| Screen | `xserver-xorg`, `lightdm`, a small window manager (`openbox`), `xinput`, `x11-xserver-utils` |
| System | `network-manager`, `sudo`, `policykit-1-gnome` or similar, a file manager and a terminal for service |
| EtherCAT (optional) | `ethercat-master`, `linuxcnc-ethercat` from their own repository |

Left out: the office suite, mail, games, CAD programs, LinuxCNC's
documentation in every language, and most of the desktop.

## Steps

Do them in order; each one is useful by itself.

1. **A Debian package of the controller** (`lyemna-controller.deb`), so
   that `apt` installs and updates it. The app writes its settings beside
   the ini today, so program files (`/usr/share`) and user files
   (`~/linuxcnc/configs`) must be separated first. This is the biggest
   piece of work, and it helps every user, not only the ISO.
2. **Kiosk mode**: log in automatically and start the controller full
   screen, with a service way out to the desktop (planned).
3. **The PC image** with live-build, tried in a virtual machine.
4. **On a real PC**: realtime latency, EtherCAT, touch, install, update.
5. **The Raspberry Pi image**: a separate build. live-build's installer
   ISO is for PCs; start from Raspberry Pi OS with its
   [pi-gen](https://github.com/RPi-Distro/pi-gen) tool, or from the
   LinuxCNC Pi image.

## Sketch of the PC build

On a Debian 13 PC (a 64-bit Intel or AMD one), in a repository of its own,
`lyemna-os`:

```bash
sudo apt install live-build
mkdir lyemna-os && cd lyemna-os
lb config \
  --distribution trixie --architectures amd64 \
  --archive-areas "main contrib non-free-firmware" \
  --linux-flavours rt-amd64 \
  --debian-installer live \
  --apt-recommends false
```

```
config/
  archives/linuxcnc.list.chroot       LinuxCNC's package repository
  archives/linuxcnc.key.chroot        its signing key (check the fingerprint)
  package-lists/lyemna.list.chroot    the packages above, one per line
  packages.chroot/                    lyemna-controller_<version>_all.deb
  includes.chroot/etc/lightdm/        automatic login, start the controller
  hooks/normal/0900-lyemna.hook.chroot   last changes, run inside the image
```

```bash
sudo lb build        # makes live-image-amd64.hybrid.iso
```

Use the live-build version of Debian 13. People who built a Trixie image
with an older one got `raspi-firmware` errors, and report that
`--architectures amd64` is needed
([forum](https://forum.linuxcnc.org/9-installing-linuxcnc/57276-fixing-raspi-firmware-errors-on-the-official-amd64-iso?start=20)).

## Security

- No password shared by every copy: the user chooses it while installing.
  Automatic login is for the operator account only, without `sudo`
  rights that skip the password.
- No SSH server by default. Security updates from Debian stay on.
- Nothing starts a machine by itself: the image starts in simulation until
  the setup wizard has run.
- Publish a SHA-256 sum and a signature with each image.

## Legal

- Debian and LinuxCNC may be redistributed, modified or not, under their
  licenses. For the GPL parts we must offer the **source code** of exactly
  what is in the image: keep the package list with versions, and point to
  <https://snapshot.debian.org> or keep a copy of the sources.
- Firmware in `non-free-firmware` has its own terms: read them for each
  package.
- Call it "Lyemna OS, based on Debian and LinuxCNC". Don't use the Debian
  or LinuxCNC logo in a way that looks like an official image.

## Publishing it

A file in a GitHub release must be **smaller than 2 GiB**
([GitHub](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)).
An image above that needs another download server, with the checksum in the
release. Build it on our own PC first. Move it to GitHub Actions once the
build is stable.
