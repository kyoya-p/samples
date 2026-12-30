// 🤖 AI 作成 (Claude Fable 5.2): BSCardScouter カメラ App (Android) のビルド構成
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "BSCardScouterCamera"
include(":core", ":app")
