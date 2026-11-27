plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

android {
    namespace = "com.stickermaker.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.stickermaker.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"

        // Python 3.12 on Chaquopy targets 64-bit ABIs (arm64-v8a for phones, x86_64 for emulators)
        ndk {
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

chaquopy {
    defaultConfig {
        version = "3.12"

        // Prefer the repo's local Python 3.12 virtualenv when building on Windows or Linux
        val winVenvPython = rootProject.file(".venv/Scripts/python.exe")
        val unixVenvPython = rootProject.file(".venv/bin/python")
        if (winVenvPython.exists()) {
            buildPython(winVenvPython.absolutePath)
        } else if (unixVenvPython.exists()) {
            buildPython(unixVenvPython.absolutePath)
        }

        pip {
            install("Pillow>=10.0.0")
        }
    }

    sourceSets {
        getByName("main") {
            // Reuse the tested pure-Python package directly (zero duplication)
            srcDir("../src")
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.activity:activity-ktx:1.9.3")
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.20.0")
}
