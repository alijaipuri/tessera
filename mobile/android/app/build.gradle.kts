plugins {
    id("com.android.application")
}

// Release signing comes from the environment (CI secrets). Without it the build falls back to the
// debug key, which is fine for local testing but can't update an installed release build.
val ksPath: String? = System.getenv("TESSERA_KEYSTORE")
val ksPass: String? = System.getenv("TESSERA_KEYSTORE_PASSWORD")

android {
    namespace = "io.github.alijaipuri.tessera"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.github.alijaipuri.tessera"
        minSdk = 24
        targetSdk = 35
        versionCode = (System.getenv("TESSERA_VERSION_CODE") ?: "700").toInt()
        versionName = System.getenv("TESSERA_VERSION") ?: "0.7.0"
    }

    signingConfigs {
        if (ksPath != null && ksPass != null) {
            create("release") {
                storeFile = file(ksPath)
                storePassword = ksPass
                storeType = "pkcs12"
                keyAlias = "tessera"
                keyPassword = ksPass
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = if (ksPath != null && ksPass != null) signingConfigs.getByName("release") else signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation("androidx.webkit:webkit:1.12.1")
}
