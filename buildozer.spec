[app]
title = Binga
package.name = binga
package.domain = org.binga
source.dir = .
source.include_exts = py,png,json
source.include_patterns = assets/*,binga/*,service/*
source.exclude_dirs = tests,bin,.buildozer,.github
version = 1.0.0

requirements = python3,kivy==2.3.0,pyjnius,android,requests,urllib3,chardet,idna,certifi

orientation = portrait
fullscreen = 0
icon.filename = %(source.dir)s/assets/icon.png

# servico em primeiro plano: e ele que desenha a Binga por cima dos outros apps
services = Binga:service/main.py:foreground

# QUERY_ALL_PACKAGES: o Android 11+ precisa pra achar o reconhecedor de voz do Google
android.permissions = SYSTEM_ALERT_WINDOW,FOREGROUND_SERVICE,INTERNET,RECORD_AUDIO,POST_NOTIFICATIONS,WAKE_LOCK,QUERY_ALL_PACKAGES,REQUEST_IGNORE_BATTERY_OPTIMIZATIONS

android.api = 33
android.minapi = 24
android.ndk = 25b
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = False

# versao estavel do python-for-android (combina com o NDK 25)
p4a.branch = v2024.01.21

[buildozer]
log_level = 2
warn_on_root = 1
