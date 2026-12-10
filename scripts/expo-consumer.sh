#!/usr/bin/env bash
# Build a clean Expo consumer of this package and check what the config plugin
# does to it: pack the SDK, copy examples/expo into an empty directory, install,
# and run `expo prebuild` for Android twice.
#
# usage: scripts/expo-consumer.sh <empty output directory>
# Needs Node 22.13 or later. Builds no native code.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:?usage: scripts/expo-consumer.sh <empty output directory>}
mkdir -p "$OUT"
[ -z "$(ls -A "$OUT")" ] || { echo "refused: $OUT is not empty" >&2; exit 2; }
OUT=$(cd "$OUT" && pwd)
export CI=1 EXPO_NO_TELEMETRY=1

cd "$ROOT"
npm ci --legacy-peer-deps --ignore-scripts --no-audit --no-fund
npm run build
TGZ=$(npm pack --silent | tail -1)
cp -R examples/expo/. "$OUT/"
mv "$TGZ" "$OUT/tracescout-react-native.tgz"

cd "$OUT"
npm install --no-audit --no-fund

# The sentinels stand for real values. Nothing that prebuild writes may
# contain them.
export TRACESCOUT_PROJECT_ID=sentinel-project-value TRACESCOUT_INGEST_KEY=sentinel-ingest-value
tree_digest() { (cd android && find . -type f -print0 | sort -z | xargs -0 sha256sum); }
npx expo prebuild --platform android --no-install
tree_digest > first.sha256
# In place: without --no-clean, prebuild deletes the directory first and the
# comparison below could not fail.
npx expo prebuild --platform android --no-install --no-clean
tree_digest > second.sha256

fail=0
check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; fail=1; fi; }
MAIN=$(find android/app/src/main -name MainApplication.kt)
PROPS=android/gradle.properties
check 'a second prebuild in place changes no file' 'cmp -s first.sha256 second.sha256'
check 'one block in MainApplication' '[ "$(grep -c "@generated begin @tracescout/react-native" "$MAIN")" = 1 ]'
check 'one block in app/build.gradle' '[ "$(grep -c "@generated begin @tracescout/react-native" android/app/build.gradle)" = 1 ]'
check 'minSdk is 26, once' '[ "$(grep -c "^android.minSdkVersion=26$" $PROPS)" = 1 ]'
check 'optional capture is off' '[ "$(grep -cE "set(Frames|NetworkCapture|InteractionCapture)Enabled\(this, false\)" "$MAIN")" = 3 ]'
check 'no build value in the generated project' '! grep -rqE "sentinel-(project|ingest)-value" android app.json'
npx expo-modules-autolinking react-native-config --json --platform android > autolinking.json
check 'the native module autolinks' 'grep -q "com.tracescout.rn.react.TraceScoutRnPackage" autolinking.json'

# Control: a plugin that forgets to remove its earlier block must be noticed.
EDITS=node_modules/@tracescout/react-native/plugin/edits.js
cp "$EDITS" edits.saved
sed -i 's/^function stripBlock(contents, what) {/&\n  return contents;/' "$EDITS"
if cmp -s "$EDITS" edits.saved; then echo 'FAIL control: the mutation did not apply'; fail=1; fi
if npx expo prebuild --platform android --no-install --no-clean >/dev/null 2>&1; then tree_digest > mutant.sha256; else : > mutant.sha256; fi
check 'control: a repeated block is caught' '! cmp -s first.sha256 mutant.sha256'
mv edits.saved "$EDITS"
npx expo prebuild --platform android --no-install
tree_digest > restored.sha256
check 'a clean prebuild gives the first result again' 'cmp -s first.sha256 restored.sha256'

# Control: the same checks must be able to fail. Without the plugin, none of
# the plugin's work is present.
mkdir control
cp -R App.js index.js package.json node_modules control/
node -e "const c=require('./app.json');c.expo.plugins=c.expo.plugins.filter(p=>!String(p).startsWith('@tracescout'));require('fs').writeFileSync('control/app.json',JSON.stringify(c))"
(cd control && npx expo prebuild --platform android --no-install >/dev/null)
check 'control: without the plugin nothing is configured' '! grep -rq "RnSecureConfig\|TRACESCOUT_INGEST_KEY\|android.minSdkVersion=26" control/android'
rm -rf control
exit $fail
