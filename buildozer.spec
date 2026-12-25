[app]

# Uygulama bilgileri
title = Türk Damasi
package.name = turkdamasi
package.domain = com.ahmet
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,wav
version = 2.0

# Kivy ve pyjnius (Android immersive modu icin) gerekir
requirements = python3,kivy==2.3.0

orientation = portrait
fullscreen = 0

# Dosya/depolama izni gerekmiyor: ses dosyalari uygulamanin kendi klasorune yazilir
android.permissions =

android.api = 34
android.minapi = 21
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1
