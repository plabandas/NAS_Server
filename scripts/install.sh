#!/bin/sh
# Install the orangenas command from this folder. Run it with --dry-run first to see the plan.
#
# It adds one program, a configuration file, a few systemd units and a system user without rights
# for the dashboard. It does not download anything, install packages, start services, open ports or
# touch any drive.

set -eu
umask 022
PATH=$PATH:/usr/sbin:/sbin # missing after a plain "su"

python=/usr/bin/python3
destdir=${DESTDIR:-}
program=$destdir/usr/local/bin/orangenas
config_dir=$destdir/etc/orangenas
unit_dir=$destdir/etc/systemd/system
log=$destdir/var/log/orangenas-install.log
user=orangenas
user_comment="OrangeNAS dashboard"
dry_run=no
assume_yes=no

usage() {
    cat <<'EOF'
Usage: sudo ./scripts/install.sh [--dry-run] [--yes]

  --dry-run  show what would be done and change nothing
  --yes      do not ask for confirmation
  --help     show this text

Set DESTDIR to install into a separate folder, for example to build a package.
EOF
}

fail() {
    printf 'install: %s\n' "$1" >&2
    exit 1
}

say() {
    printf '%s\n' "$1"
    if [ "$dry_run" = no ] && [ -d "${log%/*}" ]; then
        printf '%s  %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" >>"$log"
    fi
}

for argument in "$@"; do
    case $argument in
        --dry-run) dry_run=yes ;;
        --yes) assume_yes=yes ;;
        --help) usage; exit 0 ;;
        *) usage >&2; exit 64 ;;
    esac
done

source_dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
[ -f "$source_dir/src/orangenas/cli.py" ] || fail "run this from a complete copy of the repository"
[ -x "$python" ] || fail "$python is missing; install it with: apt install python3"
"$python" -c 'import sys; sys.exit(sys.version_info < (3, 11))' ||
    fail "Python 3.11 or newer is needed. Debian 12 and 13 include it."

export PYTHONDONTWRITEBYTECODE=1

# When building a package, the machine that will run it is a different one.
if [ -z "$destdir" ]; then
    echo "Checking this system..."
    status=0
    PYTHONPATH=$source_dir/src "$python" -P -m orangenas environment || status=$?
    [ "$status" -le 1 ] || fail "this system is not supported; see the failed checks above"
    echo
fi

# Succeeds only for a file that an earlier run of this script made.
is_orangenas() {
    "$python" -I - "$1" <<'EOF'
import sys, zipfile
try:
    with zipfile.ZipFile(sys.argv[1]) as archive:
        archive.getinfo("orangenas/cli.py")
except (OSError, KeyError, zipfile.BadZipFile):
    sys.exit(1)
EOF
}

action="Install"
if [ -L "$program" ]; then
    fail "$program is a link that this script did not make; move it away first"
elif [ -e "$program" ]; then
    is_orangenas "$program" || fail "$program is another program; move it away first"
    action="Update"
fi

# The comment tells our own user from a person who happens to have the same name.
create_user=no
if [ -z "$destdir" ]; then
    case $(getent passwd "$user" || true) in
        '') create_user=yes ;;
        *":$user_comment:"*) ;;
        *) fail "there is already a user called $user, which this script did not make" ;;
    esac
fi

echo "This will:"
echo "  - $action $program"
if [ -e "$config_dir/config.toml" ]; then
    echo "  - Keep your configuration in $config_dir/config.toml"
else
    echo "  - Create $config_dir/config.toml, with every setting at its default"
fi
for unit in "$source_dir"/systemd/orangenas-*; do
    echo "  - Install $unit_dir/${unit##*/} (not started)"
done
if [ "$create_user" = yes ]; then
    echo "  - Create the system user $user, which cannot log in, to run the dashboard"
fi
echo "  - Write a log to $log"
echo "Nothing will be started, downloaded or opened to the network."
echo

if [ "$dry_run" = yes ]; then
    echo "Dry run: nothing was changed."
    exit 0
fi
if [ -z "$destdir" ] && [ "$(id -u)" -ne 0 ]; then
    fail "run this with sudo"
fi
if [ "$assume_yes" = no ]; then
    [ -t 0 ] || fail "cannot ask for confirmation here; add --yes"
    printf 'Continue? [y/N] '
    read -r answer || answer=
    case $answer in
        y | Y | yes | YES) ;;
        *) echo "Nothing was changed."; exit 0 ;;
    esac
fi

# First, because nothing is installed yet if it fails.
if [ "$create_user" = yes ]; then
    useradd --system --user-group --no-create-home --home-dir /nonexistent \
        --shell /usr/sbin/nologin --comment "$user_comment" "$user"
    say "Created the system user $user"
fi

mkdir -p "${program%/*}" "$config_dir" "$unit_dir" "${log%/*}"

# Build beside the target and rename, so an interrupted update leaves the old program working.
new_program=$(mktemp "$program.XXXXXX")
trap 'rm -f "$new_program"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
"$python" -I - "$source_dir/src" "$new_program" <<'EOF'
import sys, zipapp
from pathlib import Path

def wanted(path):
    return path.parts[0] == "orangenas" and (path.suffix == ".py" or path.parts[1:2] == ("web",))

zipapp.create_archive(
    Path(sys.argv[1]),
    sys.argv[2],
    interpreter="/usr/bin/python3 -I",
    main="orangenas.cli:run",
    filter=wanted,
    compressed=True,
)
EOF
chmod 755 "$new_program"
version=$("$python" -I "$new_program" --version) || fail "the new program does not run"
mv -f "$new_program" "$program"
say "Installed $version as $program"

if [ ! -e "$config_dir/config.toml" ]; then
    install -m 644 "$source_dir/config/config.example.toml" "$config_dir/config.toml"
    say "Created $config_dir/config.toml"
fi
# An empty file means "no password yet". systemd passes it to the dashboard service.
if [ ! -e "$config_dir/dashboard-password" ]; then
    (umask 077 && : >"$config_dir/dashboard-password")
fi
for unit in "$source_dir"/systemd/orangenas-*; do
    install -m 644 "$unit" "$unit_dir/${unit##*/}"
done
say "Installed the systemd units"
if [ -z "$destdir" ] && [ -d /run/systemd/system ]; then
    systemctl daemon-reload
fi

cat <<EOF

Done. What to do next:
  orangenas status            see how the NAS is doing
  sudo orangenas doctor       check the setup and get advice
  sudo nano /etc/orangenas/config.toml

Optional, once the configuration is ready:
  sudo systemctl enable --now orangenas-monitor.timer     check every 15 minutes
  sudo systemctl enable --now orangenas-backup.timer      back up every night
  sudo systemctl enable --now orangenas-dashboard.service

To remove it: sudo ./scripts/uninstall.sh
EOF
