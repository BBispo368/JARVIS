import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

// Lê CLAUDE_API_KEY e CLAUDE_MODEL do local.properties (que NÃO vai pro git).
val localProps = Properties().apply {
    val f = rootProject.file("local.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}
fun localProp(name: String, default: String = ""): String =
    localProps.getProperty(name)?.trim()?.takeIf { it.isNotEmpty() } ?: default

// Versão única do projeto: a mesma do agente do PC (pc-agent/jarvis_pc/__init__.py).
val jarvisVersion: String = Regex("""VERSION\s*=\s*"([0-9.]+)"""")
    .find(rootProject.file("pc-agent/jarvis_pc/__init__.py").readText())
    ?.groupValues?.get(1) ?: "0.0.0"
val jarvisVersionCode: Int = jarvisVersion.split(".").map { it.toIntOrNull() ?: 0 }
    .let { (it + listOf(0, 0, 0)).take(3) }
    .let { (maj, min, pat) -> maj * 10000 + min * 100 + pat }

// Assinatura dos APKs publicados: chave vinda do secret JARVIS_KEYSTORE_B64 (decodificada pelo CI).
val releaseKeystore: String? = System.getenv("JARVIS_KEYSTORE_PATH")?.takeIf { file(it).exists() }

// Escapa pra virar um literal String válido em Java/Kotlin no BuildConfig.
fun String.asBuildConfigString(): String =
    "\"" + replace("\\", "\\\\").replace("\"", "\\\"") + "\""

android {
    namespace = "dev.breno.jarvis"
    compileSdk = 35

    defaultConfig {
        applicationId = "dev.breno.jarvis"
        minSdk = 26
        targetSdk = 35
        versionCode = jarvisVersionCode
        versionName = jarvisVersion

        buildConfigField("String", "CLAUDE_API_KEY", localProp("CLAUDE_API_KEY").asBuildConfigString())
        buildConfigField(
            "String", "CLAUDE_MODEL",
            localProp("CLAUDE_MODEL", "claude-sonnet-5-5").asBuildConfigString(),
        )
        // IA padrão: "gemini" (grátis) ou "claude". Tudo isso também pode ser mudado em Ajustes no app.
        buildConfigField("String", "JARVIS_PROVIDER", localProp("JARVIS_PROVIDER", "gemini").asBuildConfigString())
        buildConfigField("String", "GEMINI_API_KEY", localProp("GEMINI_API_KEY").asBuildConfigString())
        buildConfigField("String", "GEMINI_MODEL", localProp("GEMINI_MODEL", "gemini-3.8-flash").asBuildConfigString())
        buildConfigField("String", "PC_AGENT_REMOTE_URL", localProp("PC_AGENT_REMOTE_URL").asBuildConfigString())
        // Agente do PC (Fase 2): ex. http://192.168.0.10:8765 e o token do pc-agent/config.json
        buildConfigField("String", "PC_AGENT_URL", localProp("PC_AGENT_URL").asBuildConfigString())
        buildConfigField("String", "PC_AGENT_TOKEN", localProp("PC_AGENT_TOKEN").asBuildConfigString())
    }

    signingConfigs {
        if (releaseKeystore != null) {
            create("release") {
                storeFile = file(releaseKeystore)
                storePassword = System.getenv("JARVIS_KEYSTORE_PASSWORD") ?: "android"
                keyAlias = System.getenv("JARVIS_KEY_ALIAS") ?: "androiddebugkey"
                keyPassword = System.getenv("JARVIS_KEY_PASSWORD") ?: "android"
            }
        }
    }

    buildTypes {
        release {
            // Sem a chave (build local), o release é assinado com a chave de debug da máquina.
            signingConfig = signingConfigs.findByName("release") ?: signingConfigs.getByName("debug")
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)

    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.compose.material3)
    debugImplementation(libs.androidx.compose.ui.tooling)

    implementation(libs.okhttp)

    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)
    // O org.json do Android vira stub nos testes JVM; este é o real.
    testImplementation(libs.json)
}
