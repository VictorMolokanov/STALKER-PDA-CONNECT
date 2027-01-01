import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Ключ підпису лежить поза проєктом. Шлях до файлу з паролем: змінна STALKER_PDA_SIGNING.
val signing = System.getenv("STALKER_PDA_SIGNING")?.let { path ->
    Properties().apply { file(path).inputStream().use { load(it) } }
}

android {
    namespace = "ua.stalkerpda"
    compileSdk = 34

    defaultConfig {
        applicationId = "ua.stalkerpda"
        minSdk = 26
        targetSdk = 34
        // Android порівнює лише versionCode, тож він завжди зростає. versionName: версія проєкту, у якій апка востаннє змінилася.
        versionCode = 7
        versionName = "0.1"
    }

    signingConfigs {
        if (signing != null) {
            create("release") {
                storeFile = file(signing.getProperty("store"))
                storePassword = signing.getProperty("password")
                keyAlias = signing.getProperty("alias")
                keyPassword = signing.getProperty("password")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.findByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    // Мови спільні з програмою на комп'ютері, в апку вони копіюються під час збирання.
    sourceSets["main"].assets.srcDir(layout.buildDirectory.dir("languages"))
    lint {
        abortOnError = true
        checkReleaseBuilds = true
    }
}

val languages by tasks.registering(Copy::class) {
    from(rootDir.resolve("../lang")) { include("*.json") }
    into(layout.buildDirectory.dir("languages/lang"))
}
tasks.named("preBuild") { dependsOn(languages) }

dependencies {
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
