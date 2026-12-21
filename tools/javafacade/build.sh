#!/bin/bash
# Builds the Java facade of Fusion's Java mods into igorsbox/assets/javabridge (run after changing tools/javafacade).
# Needs a JDK 25 (javac) and teavm-interop-0.14.1.jar:  tools/javafacade/build.sh /path/to/teavm-interop-0.14.1.jar
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); out=$here/../../igorsbox/assets/javabridge; iop=$1
jdk=${JAVA_HOME:-/usr/lib/jvm/java-25-openjdk}/bin
b=$(mktemp -d); trap 'rm -rf "$b"' EXIT
javac() { "$jdk/javac" --release 25 -nowarn -cp "$1" -d "$2" $(find "$3" -name '*.java'); }
javac "$iop" "$b/game" "$here/game"
(cd "$b/game" && find . -name '*.class' | sed 's|^\./||; s|\.class$||; s|/|.|g' | sort) > "$b/game/fusion-classes.txt"
echo '{"id":"26.4.1","name":"26.4.1","stable":true}' > "$b/game/version.json"
javac "$b/game:$iop" "$b/fabric-api" "$here/fabric-api"; cp "$here/fabric-api/fabric.mod.json" "$b/fabric-api/"
javac "$b/game:$b/fabric-api" "$b/configlib" "$here/configlib"; cp "$here/configlib/fabric.mod.json" "$b/configlib/"
javac "$b/game:$b/fabric-api" "$b/runtime" "$here/runtime"
mkdir -p "$out"
for p in game fabric-api configlib runtime; do (cd "$b/$p" && "$jdk/jar" --create --date=2026-01-01T00:00:00Z --file "$out/facade-$p.jar" .); done
cp "$here/include/facade.h" "$out/"
ls -la "$out"
