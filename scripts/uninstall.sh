#!/bin/sh
# Remove what install.sh added. Backups and your own files are never touched.

set -eu
PATH=$PATH:/usr/sbin:/sbin # missing after a plain "su"

destdir=${DESTDIR:-}
program=$destdir/usr/local/bin/orangenas
config_dir=$destdir/etc/orangenas
unit_dir=$destdir/etc/systemd/system
state_dir=$destdir/var/lib/orangenas
runtime_dir=$destdir/run/orangenas
log=$destdir/var/log/orangenas-install.log
units="orangenas-monitor.timer orangenas-backup.timer orangenas-monitor.service
orangenas-backup.service orangenas-dashboard.service"
user=orangenas
dry_run=no
assume_yes=no
purge=no

usage() {
    cat <<'EOF'
Usage: sudo ./scripts/uninstall.sh [--dry-run] [--yes] [--purge]

  --dry-run  show what would be removed and change nothing
  --yes      do not ask for confirmation
  --purge    also remove the configuration, passwords and history of OrangeNAS
  --help     show this text

Copies made by "orangenas backup" always stay on the backup drive.
EOF
}

fail() {
    printf 'uninstall: %s\n' "$1" >&2
    exit 1
}

for argument in "$@"; do
    case $argument in
        --dry-run) dry_run=yes ;;
        --yes) assume_yes=yes ;;
        --purge) purge=yes ;;
        --help) usage; exit 0 ;;
        *) usage >&2; exit 64 ;;
    esac
done

# Print the files to remove, one per line. Only names that OrangeNAS itself creates are listed.
planned() {
    if [ -f "$program" ] && [ ! -L "$program" ]; then
        # The program is a zip file, and the names inside it can be read as plain text.
        if grep -aq 'orangenas/cli\.py' "$program"; then
            echo "$program"
        else
            echo "uninstall: keeping $program, which is another program" >&2
        fi
    fi
    for unit in $units; do
        echo "$unit_dir/$unit"
    done
    if [ "$purge" = yes ]; then
        for name in config.toml secrets.toml dashboard-password; do
            echo "$config_dir/$name"
        done
        for name in backups.json alerts.json events.jsonl disk-health.json lock; do
            echo "$state_dir/$name"
        done
        echo "$runtime_dir/disk-health.json"
        echo "$log"
    fi
}

list=$(planned | while IFS= read -r file; do
    if [ -e "$file" ] || [ -L "$file" ]; then printf '%s\n' "$file"; fi
done)
# Remove the user only if install.sh made it, which its comment shows.
remove_user=no
if [ -z "$destdir" ]; then
    case $(getent passwd "$user" || true) in
        *":OrangeNAS dashboard:"*) remove_user=yes ;;
    esac
fi
if [ -z "$list" ] && [ "$remove_user" = no ]; then
    echo "OrangeNAS is not installed. Nothing was changed."
    exit 0
fi

echo "This will stop the OrangeNAS services and remove:"
[ -z "$list" ] || printf '%s\n' "$list" | sed 's/^/  - /'
[ "$remove_user" = no ] || echo "  - the system user $user, which ran the dashboard"
[ "$purge" = yes ] || echo "Your configuration in $config_dir stays. Add --purge to remove it."
echo "Your backups stay where they are."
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

systemd=no
if [ -z "$destdir" ] && [ -d /run/systemd/system ]; then
    systemd=yes
    for unit in $units; do
        if [ -e "$unit_dir/$unit" ]; then
            systemctl disable --now "$unit" 2>/dev/null || true
        fi
    done
fi

printf '%s\n' "$list" | while IFS= read -r file; do
    if [ -n "$file" ]; then rm -f -- "$file"; fi
done
[ "$systemd" = no ] || systemctl daemon-reload
[ "$remove_user" = no ] || userdel "$user"

# rmdir removes a folder only if it is empty, so files that you added are safe.
if [ "$purge" = yes ]; then
    for folder in "$config_dir" "$state_dir" "$runtime_dir"; do
        if [ -d "$folder" ] && ! rmdir "$folder" 2>/dev/null; then
            echo "Kept $folder, because it contains other files."
        fi
    done
fi
echo "OrangeNAS was removed."
