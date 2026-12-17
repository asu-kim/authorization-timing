#!/usr/bin/env bash
# Make an isolated deployment from just the pinned sources.
set -euo pipefail
umask 077
root=$(pwd)
mkdir -p build raw
stage=$(mktemp -d "$root/build/auth101.XXXXXX")
git -C third_party/iotauth archive HEAD | tar -xf - -C "$stage"
# Only listener addresses differ from upstream. All policy and key code is upstream.
python3 - "$stage" <<'PY'
import pathlib,sys
p=next(pathlib.Path(sys.argv[1]).rglob('AuthServer.java'))
s=p.read_text()
for a,b,n in [
 ('new ServerSocket(properties.getEntityTcpPort())','new ServerSocket(properties.getEntityTcpPort(), 50, java.net.InetAddress.getLoopbackAddress())',1),
 ('new DatagramSocket(properties.getEntityUdpPort())','new DatagramSocket(properties.getEntityUdpPort(), java.net.InetAddress.getLoopbackAddress())',1),
 ('connector.setPort(', 'connector.setHost("127.0.0.1");\n        connector.setPort(',2)]:
    assert s.count(a)==n
    s=s.replace(a,b)
p.write_text(s)
PY
cache="$root/build/maven"
if [[ ! -d "$cache" && -d "$HOME/.m2/repository" ]]; then
  cp -R "$HOME/.m2/repository" "$cache"
fi
export MAVEN_ARGS="-Dmaven.repo.local=$cache ${MAVEN_ARGS:-}"
export npm_config_cache="$root/build/npm-cache"
export npm_config_audit=false npm_config_fund=false
for sub in examples entity/node; do
  reuse="$root/../../iotauth/$sub"
  if [[ -d "$reuse/node_modules" ]] && cmp -s "$reuse/package.json" "$stage/$sub/package.json" &&
      { [[ ! -f "$stage/$sub/package-lock.json" ]] || cmp -s "$reuse/package-lock.json" "$stage/$sub/package-lock.json"; }; then
    cp -R "$reuse/node_modules" "$stage/$sub/"
  else
    (cd "$stage/$sub" && npm install)
  fi
done
(cd "$stage/auth" && mvn -pl auth-server -am package -DskipTests)
openssl rand -hex 16 > "$stage/password"
(cd "$stage/examples" && ./generateAll.sh -g configs/privilege.graph -p "$(cat "$stage/password")")
test -s "$stage/auth/auth-server/target/auth-server-jar-with-dependencies.jar"
test -s "$stage/entity/node/example_entities/configs/net1/node1.config"
printf '%s\n' "$stage" > "$root/build/sst-deployment"
