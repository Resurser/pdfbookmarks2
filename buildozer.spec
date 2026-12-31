[app]
title = Закладки PDF
package.name = pdfbookmarks
package.domain = org.pdftools
version = 1.0.0

source.dir = .
source.include_exts = py
source.exclude_dirs = tests, bin, .venv, .github
icon.filename = %(source.dir)s/icon.png
android.presplash_color = #F2F5F7

# pip ставить ці пакети без залежностей, а без cryptography і charset-normalizer
# програма обходиться сама (див. import_pdfminer у core.py)
requirements = python3,kivy,pypdf==7.4.2,pdfminer.six==20260107

orientation = portrait, landscape
fullscreen = 0

android.api = 34
android.minapi = 24
android.archs = arm64-v8a
android.accept_sdk_license = True
# SDK ставить install_sdk.sh
android.skip_update = True
android.permissions = (name=android.permission.MANAGE_EXTERNAL_STORAGE), (name=android.permission.READ_EXTERNAL_STORAGE;maxSdkVersion=32), (name=android.permission.WRITE_EXTERNAL_STORAGE;maxSdkVersion=29)
# Прямий доступ до файлів на Android 10
android.extra_manifest_application_arguments = %(source.dir)s/manifest_application_args.xml

p4a.branch = v2026.05.09

[buildozer]
log_level = 2
warn_on_root = 1
