#!/usr/bin/env bash
# Ставить фіксовані версії Android SDK туди, де їх шукає Buildozer.
# Сам Buildozer 1.6.0 завжди бере найновіші build-tools, навіть бета-версії, і падає на них.
set -euo pipefail

SDK="$HOME/.buildozer/android/platform/android-sdk"
if [ ! -x "$SDK/tools/bin/sdkmanager" ]; then
    mkdir -p "$SDK"
    zip=$(mktemp --suffix=.zip)
    curl -fsSL --retry 3 -o "$zip" \
        https://dl.google.com/android/repository/commandlinetools-linux-6514223_latest.zip
    unzip -q "$zip" -d "$SDK"
    rm "$zip"
fi
sdkmanager=("$SDK/tools/bin/sdkmanager" "--sdk_root=$SDK")
# yes завершується через SIGPIPE — це не помилка
(yes || true) | "${sdkmanager[@]}" --licenses > /dev/null
"${sdkmanager[@]}" "platform-tools" "build-tools;34.0.0" "platforms;android-34" > /dev/null
ls "$SDK/build-tools" "$SDK/platforms"
