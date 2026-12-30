#!/usr/bin/env bash
# Run after configure.sh on macOS, with a compatible Xcode selected.
set -euo pipefail
cd "$(dirname "$0")/../.."
out="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/LiveFuel-${1:?Use Debug or Release}"
mkdir -p "$out"
args=(-workspace xcode/CoMaps.xcworkspace -scheme CoMaps -configuration "$1" -derivedDataPath "$out"
      -quiet CODE_SIGNING_REQUIRED=NO CODE_SIGNING_ALLOWED=NO COMPILER_INDEX_STORE_ENABLE=NO)
case "$1" in
  Debug)
    # Choose an available iPhone under the selected SDK. Device display names repeat across runtimes.
    sdk=$(xcrun --sdk iphonesimulator --show-sdk-version)
    device=$(xcrun simctl list devices available --json | python3 -c '
import json, sys
sdk = tuple(map(int, sys.argv[1].split(".")))
choices = []
for key, devices in json.load(sys.stdin)["devices"].items():
    if ".iOS-" not in key:
        continue
    version = tuple(map(int, key.split(".iOS-")[1].split("-")))
    for item in devices:
        if item["name"].startswith("iPhone") and (version[:2] <= sdk[:2]):
            choices.append((version, item["state"] == "Booted", item["name"], item["udid"]))
if not choices:
    sys.exit("Install an iOS Simulator runtime compatible with Xcode " + sys.argv[1])
print(max(choices)[-1])' "$sdk")
    xcrun simctl bootstatus "$device" -b
    xcodebuild test "${args[@]}" -sdk iphonesimulator -destination "platform=iOS Simulator,id=$device" \
      -resultBundlePath "$out/Test-${GITHUB_RUN_ATTEMPT:-$$}.xcresult"
    app="$out/Build/Products/Debug-iphonesimulator/CoMaps (Debug).app"
    test -d "$app"
    ditto -c -k --keepParent "$app" "$out/CoMaps-simulator.zip"
    unzip -tq "$out/CoMaps-simulator.zip"
    ;;
  Release)
    xcodebuild build "${args[@]}" -destination 'generic/platform=iOS'
    app="$out/Build/Products/Release-iphoneos/CoMaps.app"
    test -s "$app/CoMaps"
    ditto -c -k --keepParent "$app" "$out/CoMaps-unsigned-device.zip"
    unzip -tq "$out/CoMaps-unsigned-device.zip"
    echo "Unsigned build: $out/CoMaps-unsigned-device.zip"
    ;;
  *) echo "Use Debug or Release" >&2; exit 2 ;;
esac
