#!/usr/bin/env bash
set -euo pipefail

arch="${1:?expected x64 or arm64}"
case "$arch" in
  x64) deb_arch=amd64; rpm_arch=x86_64; machine='Advanced Micro Devices X86-64' ;;
  arm64) deb_arch=arm64; rpm_arch=aarch64; machine=AArch64 ;;
  *) exit 2 ;;
esac
export LC_ALL=C AKS_SKIP_MCP_CATALOG_SYNC=1
assets="$PWD/release-assets"
tmp="$(mktemp -d)"
app_pid=''
openbox >"$tmp/window-manager.log" 2>&1 &
wm_pid=$!
trap 'if [[ -n "$app_pid" ]]; then kill "$app_pid" 2>/dev/null || true; fi; kill "$wm_pid" 2>/dev/null || true; rm -rf "$tmp"' EXIT

verify_arch() {
  local header
  header="$(readelf -h "$1")"
  [[ "$header" == *"$machine"* ]]
}

verify_payload() {
  local shell="$1" resources
  resources="$(dirname "$shell")/resources"
  verify_arch "$shell"
  test -s "$resources/app.asar"
  test -s "$resources/frontend/index.html"
  test -x "$resources/backend-runtime/averqel-backend/averqel-backend"
}

smoke() {
  local label="$1" executable="$2" ready=false
  export AVERQEL_HOME="$tmp/$label-home"
  # A separate runner is required. Never attach this check to another app's API.
  if ss -H -ltn 'sport = :11001' | grep -q .; then
    echo 'Desktop smoke port 11001 is already in use.' >&2
    return 1
  fi
  "$executable" >"$tmp/$label.log" 2>&1 &
  app_pid=$!
  for _ in {1..120}; do
    kill -0 "$app_pid" 2>/dev/null || break
    if curl --fail --silent --max-time 2 http://127.0.0.1:11001/api/v1/health/ready >/dev/null &&
       xdotool search --onlyvisible --name 'AverQel Kinesis' >/dev/null 2>&1; then
      ready=true
      break
    fi
    sleep 2
  done
  if [[ "$ready" != true ]]; then
    cat "$tmp/$label.log" >&2
    return 1
  fi
  xdotool search --onlyvisible --name 'AverQel Kinesis' windowclose
  for _ in {1..15}; do
    if ! kill -0 "$app_pid" 2>/dev/null; then break; fi
    sleep 1
  done
  if kill -0 "$app_pid" 2>/dev/null; then
    echo 'The installed app did not close normally.' >&2
    return 1
  fi
  wait "$app_pid"
  app_pid=''
  for _ in {1..15}; do
    if ! ss -H -ltn 'sport = :11001' | grep -q .; then return 0; fi
    sleep 1
  done
  echo 'The packaged API is still listening after Electron shut down.' >&2
  return 1
}

deb="$assets/AverQel-Kinesis-linux-$arch.deb"
rpm="$assets/AverQel-Kinesis-linux-$arch.rpm"
image="$assets/AverQel-Kinesis-linux-$arch.AppImage"
[[ "$(dpkg-deb -f "$deb" Architecture)" == "$deb_arch" ]]
[[ "$(rpm -qp --qf '%{ARCH}' "$rpm")" == "$rpm_arch" ]]
verify_arch "$image"

deb_name="$(dpkg-deb -f "$deb" Package)"
sudo apt-get install -y "$deb"
executable="$(dpkg -L "$deb_name" | awk '/^\/opt\/.*\/averqel-kinesis-desktop$/')"
verify_payload "$executable"
smoke deb "$executable"
sudo dpkg -r "$deb_name"

# Ubuntu provides the runtime libraries above. RPM dependency resolution
# and distro-specific integration still need qualification on Fedora.
rpm_name="$(rpm -qp --qf '%{NAME}' "$rpm")"
sudo rpm -i --nodeps "$rpm"
executable="$(rpm -ql "$rpm_name" | awk '/^\/opt\/.*\/averqel-kinesis-desktop$/')"
verify_payload "$executable"
smoke rpm "$executable"
sudo rpm -e --nodeps "$rpm_name"

chmod +x "$image"
cd "$tmp"
"$image" --appimage-extract >"$tmp/extraction.log"
verify_payload "$tmp/squashfs-root/averqel-kinesis-desktop"
smoke appimage "$tmp/squashfs-root/AppRun"
