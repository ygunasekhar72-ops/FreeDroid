# Keep WebView @JavascriptInterface methods intact in R8/ProGuard release builds
-keepclassmembers class com.freehand.mobile.MobileBridge {
    @android.webkit.JavascriptInterface <methods>;
}
-keepattributes JavascriptInterface
-keepattributes *Annotation*

# Keep Chaquopy Python runtime JNI bridge intact in release builds
-keep class com.chaquo.python.** { *; }
-dontwarn com.chaquo.python.**

# Keep EncryptedSharedPreferences / Tink crypto classes
-keep class com.google.crypto.tink.** { *; }
-dontwarn com.google.crypto.tink.**
