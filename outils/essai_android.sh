#!/bin/bash
# Installe l'APK dans l'emulateur, ouvre l'appli, prend une photo et garde les captures.
mkdir -p rapport
adb install -r scanner-retro.apk | tee rapport/android.txt
adb shell pm grant fr.ganam.scanner android.permission.CAMERA
adb logcat -c
adb shell am start -W -n fr.ganam.scanner/.MainActivity >> rapport/android.txt
vu=non
for i in $(seq 1 24); do
  sleep 5
  adb shell uiautomator dump /sdcard/u.xml > /dev/null 2>&1 && adb shell cat /sdcard/u.xml > out/u.xml
  if grep -q 'consoles et accessoires' out/u.xml; then vu=oui; echo "base chargee apres $((i*5)) s" >> rapport/android.txt; break; fi
done
adb exec-out screencap -p > rapport/4-android.png
b=$(grep -o 'text="Photographier"[^>]*bounds="[^"]*"' out/u.xml | grep -o 'bounds=.*' | tr -c '0-9' ' ')
if [ -n "$b" ]; then
  set -- $b
  adb shell input tap $((($1+$3)/2)) $((($2+$4)/2)); sleep 25
  adb exec-out screencap -p > rapport/5-android-resultat.png
fi
echo "base chargee : $vu" >> rapport/android.txt
adb logcat -d | grep -iE 'chromium|AndroidRuntime|fr.ganam' | tail -60 > rapport/logcat.txt
cat rapport/android.txt
[ "$vu" = oui ]
