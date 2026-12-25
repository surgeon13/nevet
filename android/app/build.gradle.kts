// The Nevet app: Nevet's own Python server and pages (webapp.zip) with a small Android shell round them.
// Only Android's own libraries, plus Python itself (Chaquopy) with Flask and waitress, like on the Pi.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

val ownKey = System.getenv("NEVET_KEYSTORE")?.takeIf { it.isNotEmpty() && file(it).isFile }

android {
    namespace = "farm.nevet.app"
    compileSdk = 35
    defaultConfig {
        applicationId = "farm.nevet.app"
        minSdk = 24
        targetSdk = 34
        versionName = rootProject.file("VERSION").readText().trim()
        versionCode = (System.getenv("NEVET_VERSION_CODE") ?: "1").toInt()
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }
    signingConfigs {
        // The key in this folder is public (so is the repo): it lets every build install over the last one, and proves
        // nothing about who made it. A private key can be given instead (docs/ANDROID.md).
        create("nevet") {
            storeFile = if (ownKey != null) file(ownKey) else rootProject.file("nevet-public.p12")
            storeType = "PKCS12"
            storePassword = if (ownKey != null) System.getenv("NEVET_KEYSTORE_PASSWORD") else "nevet-public"
            keyAlias = if (ownKey != null) System.getenv("NEVET_KEY_ALIAS") else "nevet"
            keyPassword = storePassword
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("nevet")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    lint { checkReleaseBuilds = false }
}

chaquopy {
    defaultConfig {
        version = "3.11"
        buildPython("python3.11")
        pip { install("-r", "../../webapp/requirements.txt") }
    }
}

// Nevet itself goes in as one file, made from what's in git
val bundleWebapp = tasks.register<Exec>("bundleWebapp") {
    workingDir = rootProject.projectDir
    commandLine("python3", "bundle.py", "app/src/main/assets/webapp.zip")
}
tasks.named("preBuild") { dependsOn(bundleWebapp) }
