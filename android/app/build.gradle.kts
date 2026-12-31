plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "io.github.gurkengraeber.bankpocket"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.gurkengraeber.bankpocket"
        minSdk = 26
        // Ab 37 braucht der Zugriff aufs Heimnetz eine eigene Erlaubnis (ACCESS_LOCAL_NETWORK). Vorher einbauen.
        targetSdk = 36
        versionCode = 1
        versionName = "0.1-prototyp"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    lint {
        abortOnError = true
        // Versionen werden bewusst angehoben, eine neue soll keinen Pull Request scheitern lassen
        disable += setOf("GradleDependency", "AndroidGradlePluginVersion", "NewerVersionAvailable", "OldTargetApi")
    }
}

kotlin {
    compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) }
}

dependencies {
    implementation("androidx.core:core-ktx:1.17.0")
    implementation("androidx.activity:activity-ktx:1.11.0")
    implementation("androidx.webkit:webkit:1.14.0")
    // Web-Push ohne eigenes Firebase-Projekt: Anmeldung direkt mit dem VAPID-Schlüssel des Servers
    implementation("org.unifiedpush.android:connector:3.3.6")
    implementation("org.unifiedpush.android:embedded-fcm-distributor:3.1.0")

    testImplementation("junit:junit:4.13.2")
    androidTestImplementation("androidx.test:runner:1.7.0")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
    androidTestImplementation("androidx.test.uiautomator:uiautomator:2.3.0")
}
