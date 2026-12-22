#!/bin/sh
# Konferenz-Manager – Installer / Updater fuer Home Assistant
#
#   curl -fsSL https://raw.githubusercontent.com/SFZUlm/konferenz-manager/main/install.sh | sh
#   wget -qO-   https://raw.githubusercontent.com/SFZUlm/konferenz-manager/main/install.sh | sh
#
# Funktioniert mit:
#   - Home Assistant OS / Supervised   (im Add-on "Terminal & SSH" oder "Advanced SSH")
#   - Home Assistant Container         (Docker/Podman, auf dem Host ausfuehren)
#   - Home Assistant Core              (venv + systemd)
#   - YunoHost (homeassistant_ynh)     (auf dem YunoHost-Server als root/sudo)
#
# Optionen (als Umgebungsvariablen, z. B. "... | KM_CONFIG_DIR=/pfad sh"):
#   KM_CONFIG_DIR   HA-Konfigurationsordner (enthaelt configuration.yaml) fest vorgeben
#   KM_REF          Branch oder Tag, der installiert wird (Standard: main)
#   KM_NO_RESTART=1 Home Assistant nach der Installation nicht neu starten
#
# Das Script ist idempotent: erneut ausfuehren = Update.

set -eu

REPO="SFZUlm/konferenz-manager"
REF="${KM_REF:-main}"
DOMAIN="konferenz_manager"
TARBALL_URL="https://codeload.github.com/${REPO}/tar.gz/${REF}"

# ---------------------------------------------------------------- Ausgabe
if [ -t 1 ]; then
  C_B="$(printf '\033[1m')"; C_G="$(printf '\033[32m')"; C_Y="$(printf '\033[33m')"
  C_R="$(printf '\033[31m')"; C_0="$(printf '\033[0m')"
else
  C_B=""; C_G=""; C_Y=""; C_R=""; C_0=""
fi
info() { printf '%s==>%s %s\n' "$C_B" "$C_0" "$*"; }
ok()   { printf '%s OK%s %s\n' "$C_G" "$C_0" "$*"; }
warn() { printf '%s !!%s %s\n' "$C_Y" "$C_0" "$*" >&2; }
die()  { printf '%sFEHLER:%s %s\n' "$C_R" "$C_0" "$*" >&2; exit 1; }

have() { command -v "$1" >/dev/null 2>&1; }

# ---------------------------------------------------------------- Rechte
SUDO=""
if [ "$(id -u)" -ne 0 ]; then
  if have sudo; then SUDO="sudo"; fi
fi
as_root() { if [ -n "$SUDO" ]; then $SUDO "$@"; else "$@"; fi; }

# ------------------------------------------------- Konfig-Ordner finden
CANDIDATES=""
add_candidate() {
  d="${1%/}"
  [ -n "$d" ] || return 0
  as_root test -f "$d/configuration.yaml" 2>/dev/null || return 0
  # Symlinks aufloesen (z. B. /config -> /homeassistant im SSH-Add-on)
  r="$(as_root readlink -f "$d" 2>/dev/null || true)"
  [ -n "$r" ] && d="$r"
  case "
$CANDIDATES
" in *"
$d
"*) return 0 ;; esac
  CANDIDATES="${CANDIDATES:+$CANDIDATES
}$d"
}

RESTART_KIND=""   # ha | docker | systemd
RESTART_TARGET=""

# 1) Laufende hass-Prozesse (Core, YunoHost, venv): "--config X" / "-c X"
detect_from_processes() {
  have ps || return 0
  ps -eo pid=,user=,args= 2>/dev/null | while read -r pid user args; do
    case "$args" in
      *"/hass "*|*"/hass"|"hass "*|"hass"|*"homeassistant "*|*"-m homeassistant"*) ;;
      *) continue ;;
    esac
    case "$args" in *docker*|*containerd*|*podman*|*grep*) continue ;; esac
    # Prozesse in Containern ueberspringen (werden ueber docker/podman erkannt)
    if [ -r "/proc/$pid/cgroup" ] && grep -qE 'docker|libpod|containerd|kubepods' "/proc/$pid/cgroup" 2>/dev/null; then
      continue
    fi
    cfg=""
    set -f
    # shellcheck disable=SC2086
    set -- $args
    set +f
    while [ $# -gt 0 ]; do
      case "$1" in
        --config|-c) shift; cfg="${1:-}"; break ;;
        --config=*)  cfg="${1#--config=}"; break ;;
      esac
      shift
    done
    if [ -z "$cfg" ]; then
      home="$(getent passwd "$user" 2>/dev/null | cut -d: -f6)"
      [ -n "$home" ] && cfg="$home/.homeassistant"
    fi
    cfg="$(printf '%s' "$cfg" | tr -d '"')"
    unit=""
    if [ -r "/proc/$pid/cgroup" ]; then
      unit="$(sed -n 's#.*/\([^/]*\.service\)$#\1#p' "/proc/$pid/cgroup" | head -n1)"
    fi
    printf '%s|%s\n' "$cfg" "$unit"
  done
}

# 2) Docker/Podman-Container (HA Container, Supervised-Host)
detect_from_containers() {
  for rt in docker podman; do
    have "$rt" || continue
    as_root "$rt" ps --format '{{.Names}} {{.Image}}' 2>/dev/null | while read -r name image; do
      case "$image" in
        *home-assistant*|*homeassistant*) ;;
        *) continue ;;
      esac
      case "$image" in *supervisor*|*addon*|*observer*|*multicast*|*audio*|*dns*|*cli*) continue ;; esac
      src="$(as_root "$rt" inspect -f '{{range .Mounts}}{{if eq .Destination "/config"}}{{.Source}}{{end}}{{end}}' "$name" 2>/dev/null || true)"
      [ -n "$src" ] && printf '%s|%s:%s\n' "$src" "$rt" "$name"
    done
  done
}

find_config_dir() {
  if [ -n "${KM_CONFIG_DIR:-}" ]; then
    as_root test -f "$KM_CONFIG_DIR/configuration.yaml" \
      || die "In KM_CONFIG_DIR=$KM_CONFIG_DIR liegt keine configuration.yaml."
    CONFIG_DIR="${KM_CONFIG_DIR%/}"
    return
  fi

  PROC_HITS="$(detect_from_processes || true)"
  CONT_HITS="$(detect_from_containers || true)"

  for line in $PROC_HITS $CONT_HITS; do add_candidate "${line%%|*}"; done

  # 3) Bekannte Standardpfade
  for d in \
    /config /homeassistant /root/config \
    /usr/share/hassio/homeassistant /var/lib/homeassistant \
    /home/yunohost.app/homeassistant /home/yunohost.app/homeassistant/.homeassistant \
    /home/homeassistant/.homeassistant /srv/homeassistant/config /opt/homeassistant/config \
    "${HOME:-/root}/.homeassistant" "${HOME:-/root}/homeassistant"
  do add_candidate "$d"; done
  # YunoHost-Mehrfachinstallationen (homeassistant__2 ...)
  for d in /home/yunohost.app/homeassistant__*; do add_candidate "$d"; done

  n="$(printf '%s' "$CANDIDATES" | grep -c . || true)"
  if [ "$n" -eq 0 ]; then
    die "Kein Home-Assistant-Konfigurationsordner gefunden.
       Bitte Pfad angeben, z. B.:
       curl -fsSL https://raw.githubusercontent.com/${REPO}/main/install.sh | KM_CONFIG_DIR=/pfad/zu/config sh"
  elif [ "$n" -eq 1 ]; then
    CONFIG_DIR="$CANDIDATES"
  else
    warn "Mehrere Home-Assistant-Installationen gefunden:"
    i=1
    printf '%s\n' "$CANDIDATES" | while read -r c; do printf '     %d) %s\n' "$i" "$c"; i=$((i+1)); done
    if { printf 'Nummer waehlen [1]: ' >/dev/tty; } 2>/dev/null; then
      read -r choice </dev/tty || die "Keine Eingabe. Bitte mit KM_CONFIG_DIR=... festlegen."
      choice="${choice:-1}"
      CONFIG_DIR="$(printf '%s\n' "$CANDIDATES" | sed -n "${choice}p")"
      [ -n "$CONFIG_DIR" ] || die "Ungueltige Auswahl."
    else
      die "Bitte mit KM_CONFIG_DIR=... festlegen."
    fi
  fi

  # Neustart-Methode zum gewaehlten Ordner merken
  for line in $PROC_HITS; do
    [ "${line%%|*}" = "$CONFIG_DIR" ] || continue
    u="${line#*|}"; [ -n "$u" ] && { RESTART_KIND="systemd"; RESTART_TARGET="$u"; }
  done
  for line in $CONT_HITS; do
    [ "${line%%|*}" = "$CONFIG_DIR" ] || continue
    RESTART_KIND="docker"; RESTART_TARGET="${line#*|}"
  done
  if [ -z "$RESTART_KIND" ] && have ha; then
    case "$CONFIG_DIR" in
      /config|/homeassistant|/root/config|/usr/share/hassio/homeassistant) RESTART_KIND="ha" ;;
    esac
  fi
  if [ -z "$RESTART_KIND" ] && have systemctl; then
    case "$CONFIG_DIR" in
      /home/yunohost.app/*)
        app="${CONFIG_DIR#/home/yunohost.app/}"; app="${app%%/*}"
        RESTART_KIND="systemd"; RESTART_TARGET="${app}.service" ;;
    esac
  fi
}

# ---------------------------------------------------------------- Download
download() {
  if have curl; then curl -fsSL "$1" -o "$2"
  elif have wget; then wget -qO "$2" "$1"
  else die "Weder curl noch wget gefunden."
  fi
}

restart_ha() {
  [ "${KM_NO_RESTART:-0}" = "1" ] && { warn "Neustart uebersprungen (KM_NO_RESTART=1). Bitte Home Assistant neu starten."; return; }
  case "$RESTART_KIND" in
    ha)
      info "Starte Home Assistant neu (ha core restart) ..."
      ha core restart >/dev/null 2>&1 && ok "Neustart ausgeloest." || warn "Neustart fehlgeschlagen – bitte in HA unter Einstellungen > System neu starten." ;;
    docker)
      rt="${RESTART_TARGET%%:*}"; name="${RESTART_TARGET#*:}"
      info "Starte Container '$name' neu ..."
      as_root "$rt" restart "$name" >/dev/null && ok "Neustart ausgeloest." || warn "Neustart fehlgeschlagen – bitte manuell neu starten." ;;
    systemd)
      info "Starte Dienst '$RESTART_TARGET' neu ..."
      as_root systemctl restart "$RESTART_TARGET" && ok "Neustart ausgeloest." || warn "Neustart fehlgeschlagen – bitte manuell neu starten." ;;
    *)
      warn "Neustart-Methode nicht erkannt. Bitte Home Assistant jetzt neu starten (Einstellungen > System > Neu starten)." ;;
  esac
}

# ---------------------------------------------------------------- Ablauf
main() {
  printf '%sKonferenz-Manager Installer%s (%s@%s)\n' "$C_B" "$C_0" "$REPO" "$REF"
  have tar || die "tar wird benoetigt."

  find_config_dir
  ok "Home-Assistant-Konfiguration: $CONFIG_DIR"

  TMP="$(mktemp -d 2>/dev/null || mktemp -d -t km)"
  trap 'rm -rf "$TMP"' EXIT INT TERM

  info "Lade $REPO ($REF) ..."
  download "$TARBALL_URL" "$TMP/src.tar.gz" || die "Download fehlgeschlagen: $TARBALL_URL"
  tar -xzf "$TMP/src.tar.gz" -C "$TMP"
  SRC="$(find "$TMP" -mindepth 3 -maxdepth 3 -type d -name "$DOMAIN" -path "*/custom_components/*" | head -n1)"
  [ -n "$SRC" ] && [ -f "$SRC/manifest.json" ] || die "custom_components/$DOMAIN nicht im Archiv gefunden."
  VERSION="$(sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$SRC/manifest.json" | head -n1)"

  DEST_PARENT="$CONFIG_DIR/custom_components"
  DEST="$DEST_PARENT/$DOMAIN"
  OWNER="$(as_root stat -c '%u:%g' "$CONFIG_DIR" 2>/dev/null || echo "")"

  as_root mkdir -p "$DEST_PARENT"
  if as_root test -d "$DEST"; then
    info "Vorhandene Installation wird aktualisiert ..."
    as_root rm -rf "$DEST.new"
  fi
  as_root cp -R "$SRC" "$DEST.new"
  as_root rm -rf "$DEST.new/__pycache__"
  as_root rm -rf "$DEST.old"
  if as_root test -d "$DEST"; then as_root mv "$DEST" "$DEST.old"; fi
  as_root mv "$DEST.new" "$DEST"
  as_root rm -rf "$DEST.old"

  if [ -n "$OWNER" ] && [ "$OWNER" != "0:0" ]; then
    as_root chown "$OWNER" "$DEST_PARENT" 2>/dev/null || true
    as_root chown -R "$OWNER" "$DEST" 2>/dev/null || true
  fi
  ok "Konferenz-Manager ${VERSION:+v$VERSION }installiert nach $DEST"

  restart_ha

  cat <<EOF

${C_B}Naechste Schritte:${C_0}
  1. Einstellungen > Geraete & Dienste > Integration hinzufuegen > "Konferenz-Manager"
  2. Dashboard bearbeiten > Karte hinzufuegen > Manuell:
       type: custom:konferenz-manager-card
  3. Nach einem Update den Browser-Cache leeren (Strg+F5).
EOF
}

main "$@"
