#!/usr/bin/env bash
# Build, apply, or restore a custom dark sunset GDM login screen theme.
#
# Usage:
#   sudo apply-gdm-theme.sh [--apply|--restore|--test-build]

set -euo pipefail

SRC_GRESOURCE="/usr/share/gnome-shell/theme/Yaru/gnome-shell-theme.gresource"
OUT_DIR="/usr/local/share/gnome-shell"
OUT_GRESOURCE="${OUT_DIR}/gdm-sunset-theme.gresource"
WALLPAPER="${GDM_WALLPAPER:-$HOME/Pictures/Wallpapers/Sunset/twilight-island-sea.jpg}"
USER_HOME="${SUDO_USER:+$(getent passwd "$SUDO_USER" | cut -d: -f6)}"
USER_HOME="${USER_HOME:-$HOME}"

# Extract Yaru gresource, inject dark sunset login CSS, and recompile gresource.
# Globals:
#   SRC_GRESOURCE, WALLPAPER
# Arguments:
#   $1 - Output .gresource file path.
# Returns:
#   0 on successful build, 1 if source gresource or wallpaper is missing.
build_gresource() {
  local target_file="$1"
  local workdir
  workdir=$(mktemp -d /tmp/gdm-theme-build.XXXXXX)

  if [[ ! -f "$SRC_GRESOURCE" ]]; then
    rm -rf "$workdir"
    echo "ERROR: Source gresource not found: $SRC_GRESOURCE" >&2
    return 1
  fi
  if [[ ! -f "$WALLPAPER" ]]; then
    rm -rf "$workdir"
    echo "ERROR: Wallpaper not found: $WALLPAPER" >&2
    return 1
  fi

  local extract_dir="$workdir/theme"
  mkdir -p "$extract_dir"

  # Extract all resources preserving paths under /org/gnome/shell/theme/
  local prefix="/org/gnome/shell/theme/"
  local res rel
  while IFS= read -r res; do
    rel="${res#${prefix}}"
    mkdir -p "$extract_dir/$(dirname "$rel")"
    gresource extract "$SRC_GRESOURCE" "$res" > "$extract_dir/$rel"
  done < <(gresource list "$SRC_GRESOURCE")

  # Copy wallpaper into Yaru theme dir
  cp "$WALLPAPER" "$extract_dir/Yaru/gdm-background.jpg"

  # Append login screen background & frosted dark overlay styling to Yaru CSS files
  local css_patch='
/* === Custom GDM Sunset Dark Theme === */
#lockDialogGroup {
  background-color: #1a1b26;
  background-image: url("resource:///org/gnome/shell/theme/Yaru/gdm-background.jpg");
  background-repeat: no-repeat;
  background-size: cover;
  background-position: center;
}
.login-dialog {
  background-color: rgba(18, 20, 28, 0.42);
}
.login-dialog-user-list-view .login-dialog-user-list .login-dialog-user-list-item:hover,
.login-dialog-user-list-view .login-dialog-user-list .login-dialog-user-list-item:focus {
  background-color: rgba(255, 255, 255, 0.14);
  border-radius: 12px;
}
'
  for css_name in gnome-shell.css gnome-shell-dark.css; do
    if [[ -f "$extract_dir/Yaru/$css_name" ]]; then
      printf '%s\n' "$css_patch" >> "$extract_dir/Yaru/$css_name"
    fi
  done

  # Build gresource.xml manifest
  {
    echo '<?xml version="1.0" encoding="UTF-8"?>'
    echo '<gresources>'
    echo '  <gresource prefix="/org/gnome/shell/theme">'
    (cd "$extract_dir" && find . -type f | sed 's|^\./||' | sort | while IFS= read -r f; do
      echo "    <file>${f}</file>"
    done)
    echo '  </gresource>'
    echo '</gresources>'
  } > "$extract_dir/gnome-shell-theme.gresource.xml"

  glib-compile-resources \
    --sourcedir="$extract_dir" \
    --target="$target_file" \
    "$extract_dir/gnome-shell-theme.gresource.xml"

  rm -rf "$workdir"
  echo "Built gresource OK: $target_file ($(stat -c%s "$target_file") bytes)"
}

# Compile and register the custom GDM theme via update-alternatives and dconf.
# Globals:
#   OUT_DIR, OUT_GRESOURCE, USER_HOME
# Arguments:
#   None
apply_gdm() {
  if [[ $EUID -ne 0 ]]; then
    echo "Please run with sudo: sudo $0" >&2
    exit 1
  fi

  mkdir -p "$OUT_DIR"
  build_gresource "$OUT_GRESOURCE"

  update-alternatives --install \
    /usr/share/gnome-shell/gdm-theme.gresource \
    gdm-theme.gresource \
    "$OUT_GRESOURCE" 50
  update-alternatives --set gdm-theme.gresource "$OUT_GRESOURCE"

  # Make cursor & UI fonts readable by gdm user
  if [[ -d "${USER_HOME}/.icons/Bibata-Modern-Ice" && ! -d /usr/share/icons/Bibata-Modern-Ice ]]; then
    cp -r "${USER_HOME}/.icons/Bibata-Modern-Ice" /usr/share/icons/
  fi
  mkdir -p /usr/local/share/fonts/gdm-ui
  for fdir in "${USER_HOME}/.local/share/fonts/Inter" "${USER_HOME}/.local/share/fonts/HarmonyOS-Sans-SC"; do
    if [[ -d "$fdir" ]]; then
      cp -n "$fdir"/*.ttf /usr/local/share/fonts/gdm-ui/ 2>/dev/null || true
    fi
  done
  fc-cache -f /usr/local/share/fonts/gdm-ui >/dev/null 2>&1 || true

  # Configure GDM dconf profile & overrides
  mkdir -p /etc/dconf/profile /etc/dconf/db/gdm.d
  if [[ ! -f /etc/dconf/profile/gdm ]]; then
    cat > /etc/dconf/profile/gdm <<'EOF'
user-db:user
system-db:gdm
file-db:/usr/share/gdm/greeter-dconf-defaults
EOF
  fi

  cat > /etc/dconf/db/gdm.d/01-custom-theme <<'EOF'
[org/gnome/desktop/interface]
color-scheme='prefer-dark'
cursor-theme='Bibata-Modern-Ice'
font-name='Inter 10'
font-antialiasing='rgba'
font-hinting='slight'
EOF

  dconf update
  echo "Done! GDM login screen theme applied. It will take effect on next logout/reboot."
  echo "To revert anytime: sudo $0 --restore"
}

# Remove the custom GDM alternative and dconf override, restoring Ubuntu Yaru.
# Globals:
#   OUT_GRESOURCE
# Arguments:
#   None
restore_gdm() {
  if [[ $EUID -ne 0 ]]; then
    echo "Please run with sudo: sudo $0 --restore" >&2
    exit 1
  fi

  update-alternatives --remove gdm-theme.gresource "$OUT_GRESOURCE" 2>/dev/null || true
  update-alternatives --auto gdm-theme.gresource 2>/dev/null || true
  rm -f "$OUT_GRESOURCE" /etc/dconf/db/gdm.d/01-custom-theme
  dconf update
  echo "Restored default Ubuntu Yaru GDM login screen."
}

case "${1:-}" in
  --test-build)
    tmp_out="/tmp/test-gdm-sunset-theme.gresource"
    build_gresource "$tmp_out"
    gresource list "$tmp_out" | grep -E 'gdm-background|gnome-shell(-dark)?\.css$'
    rm -f "$tmp_out"
    ;;
  --restore)
    restore_gdm
    ;;
  ""|--apply)
    apply_gdm
    ;;
  *)
    echo "Usage: $0 [--apply|--restore|--test-build]" >&2
    exit 1
    ;;
esac
