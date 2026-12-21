#!/bin/bash
# Called with an empty environment by install-core, after licensing and user creation.
set -euo pipefail
umask 022
src="$(cd "$(dirname "$0")" && pwd)"
name="$1"
[[ "$name" =~ ^[a-z][a-z0-9-]{0,30}$ ]]
uid="$(id -u "$name")"
[ "$uid" -ge 1000 ]
root=/opt/nooman-models
install -d -m 755 "$root" "$root/models" /etc/nooman-models
exec 8>"$root/install.lock"
flock -w 1200 8
register_client() {
  local profile="/etc/nooman-models/$uid.local"
  echo "$name" > "$profile.tmp"
  mv -fT "$profile.tmp" "$profile"
  runuser -u "$name" -- /usr/bin/python3 -IB "$root/client.py" --check
}
# The shared runtime belongs to the host. Adding a profile is never an
# implicit upgrade or restart of the other agents' working service.
if [ -f "$root/protocol-1" ] && systemctl is-active --quiet nooman-models.service; then
  register_client
  exit 0
fi
unit=/etc/systemd/system/nooman-models.service
for tool in /usr/bin/ffmpeg /usr/bin/curl /usr/bin/python3; do
  [ -x "$tool" ] || missing=1
done
if [ "${missing:-0}" = 1 ] || ! /usr/bin/python3 -c 'import ensurepip, numpy' 2>/dev/null; then
  apt-get -o DPkg::Lock::Timeout=120 update -qq
  apt-get -o DPkg::Lock::Timeout=120 install -y --no-install-recommends python3-venv python3-numpy ffmpeg curl ca-certificates
fi
restart=0
# Keep good downloads across retries. A partial response must never replace a model.
model() {
  local name="$1" digest="$2" url="$3" file
  file="$root/models/$name"
  if echo "$digest  $file" | sha256sum --check --status 2>/dev/null; then return; fi
  curl -fsSL --proto '=https' --retry 3 --connect-timeout 20 --speed-time 90 --speed-limit 1024 \
    --max-time 900 --output "$file.part" "$url"
  echo "$digest  $file.part" | sha256sum --check --status || { echo "Invalid model: $name" >&2; exit 1; }
  chmod 644 "$file.part"
  mv -fT "$file.part" "$file"
  restart=1
}
e5=https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78
model tokenizer.json 0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39 "$e5/tokenizer.json"
model model_int8.onnx 4d24e2bc01a447951524466ef533e52944bf48509e6552810bcee1a2711cb02c "$e5/onnx/model_int8.onnx"
model parakeet-ultra-Q8_0.gguf 007a59761e9258779f189df396b50d12b83bb5b79e66df4b955c230d2f2a0a59 \
  https://huggingface.co/handy-computer/parakeet-ultra-gguf/resolve/39eeb55181f0d354fd934f06e92fd8d5037fed8e/parakeet-ultra-Q8_0.gguf
if ! cmp -s "$src/requirements.txt" "$root/requirements.txt" || ! "$root/venv/bin/python" -IB -c 'import transcribe_cpp,onnxruntime,numpy,tokenizers' 2>/dev/null; then
  /usr/bin/python3 -m venv "$root/venv"
  "$root/venv/bin/python" -I -m pip --isolated install --disable-pip-version-check --no-deps --only-binary=:all: \
    --require-hashes -r "$src/requirements.txt"
  install -m 644 "$src/requirements.txt" "$root/requirements.txt"
  restart=1
fi
for file in service.py client.py NOTICE; do
  if ! cmp -s "$src/$file" "$root/$file"; then
    install -m 644 "$src/$file" "$root/$file.tmp"
    mv -fT "$root/$file.tmp" "$root/$file"
    restart=1
  fi
done
if ! cmp -s "$src/nooman-models.service" "$unit"; then
  install -m 644 "$src/nooman-models.service" "$unit"
  systemctl daemon-reload
  restart=1
fi
systemctl enable nooman-models.service
if [ "$restart" = 1 ]; then
  systemctl restart nooman-models.service 8>&-
else
  systemctl start nooman-models.service 8>&-
fi
register_client
touch "$root/protocol-1"
