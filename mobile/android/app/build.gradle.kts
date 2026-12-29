plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "io.github.sevenatenein.opentex"
    compileSdk = 36
    defaultConfig {
        applicationId = "io.github.sevenatenein.opentex"
        minSdk = 29
        targetSdk = 36
        versionCode = 157
        versionName = "0.27.0"
    }
    // The pages of mobile/web, TeX included. TeX's data is not packed again: it is read in pieces.
    sourceSets["main"].assets.srcDir("../../web/dist")
    androidResources { noCompress += listOf("data", "wasm") }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin { compilerOptions { jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17 } }

dependencies {
    implementation("androidx.activity:activity-ktx:1.11.0")
    implementation("androidx.core:core-ktx:1.17.0")
    implementation("androidx.webkit:webkit:1.14.0")
}
