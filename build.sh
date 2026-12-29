#!/bin/bash
# Compile l'APK sans Gradle. Paquets : aapt apksigner zipalign dalvik-exchange libandroid-23-java, JDK 8+.
set -e
cd "$(dirname "$0")"
unset JAVA_TOOL_OPTIONS
JAR=/usr/lib/android-sdk/platforms/android-23/android.jar
rm -rf out && mkdir -p out/cls out/a/assets
cp -r www out/a/assets/
javac -nowarn -source 8 -target 8 -bootclasspath "$JAR" -d out/cls $(find src -name '*.java') 2>&1 | grep -v -i warning || true
test -f out/cls/fr/ganam/scanner/MainActivity.class
dalvik-exchange --dex --min-sdk-version=24 --output=out/classes.dex out/cls
aapt package -f -M AndroidManifest.xml -S res -A out/a/assets -I "$JAR" -0 arsc -0 onnx -F out/base.apk
(cd out && aapt add base.apk classes.dex > /dev/null)
zipalign -f 4 out/base.apk out/aligne.apk
# CLE_JKS_B64 : la cle de signature, en base64, dans les secrets GitHub. Sans elle, cle jetable.
if [ -n "$CLE_JKS_B64" ]; then echo "$CLE_JKS_B64" | tr -d '[:space:]' | base64 -d > out/cle.jks; echo "Signature : cle du projet"
elif [ -f cle.jks ]; then cp cle.jks out/cle.jks
else
  echo "Signature : cle jetable"; touch out/jetable
  keytool -genkeypair -keystore out/cle.jks -storepass scanner -keypass scanner -alias scanner -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Scanner retro"
fi
apksigner sign --ks out/cle.jks --ks-pass pass:"${CLE_MDP:-scanner}" --min-sdk-version 24 --out scanner-retro.apk out/aligne.apk
rm -f out/cle.jks
apksigner verify --verbose --min-sdk-version 24 scanner-retro.apk
