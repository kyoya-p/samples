// AI: playmat2 UI 状態機械 (spec/BSPlaymatUI.tla) を TLC で網羅モデル検査するテスト。AI 生成。
package bstools.tla

import kotlinx.cinterop.*
import platform.posix.*
import kotlin.test.*

@OptIn(ExperimentalForeignApi::class)
class TlaUiModelTest {

    @Test
    fun testPlaymatUiModelCheckingPassesAllInvariants() {
        val jar = TlaChoiceEngine.resolveJar()
            ?: fail("tla2tools.jar が見つかりません (TLA2TOOLS_JAR を設定するか mise で http:tla2tools を導入)")
        val specDir = TlaChoiceEngine.resolveSpecDir()
            ?: fail("tlaengine/spec ディレクトリが見つかりません")
        val tlaPath = "$specDir\\BSPlaymatUI.tla"
        val cfgPath = "$specDir\\BSPlaymatUI.cfg"
        assertTrue(access(tlaPath, F_OK) == 0, "BSPlaymatUI.tla が見つかりません: $tlaPath")
        assertTrue(access(cfgPath, F_OK) == 0, "BSPlaymatUI.cfg が見つかりません: $cfgPath")

        val baseTemp = (getenv("TEMP")?.toKString() ?: getenv("TMP")?.toKString() ?: ".").replace('/', '\\')
        val metaDir = "$baseTemp\\bs_ui_tla_meta_${getpid()}"
        val cmd = "cd /d \"$specDir\" && \"${TlaChoiceEngine.javaCommand}\" -Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8 -Dstderr.encoding=UTF-8 " +
            "-XX:+UseSerialGC -XX:TieredStopAtLevel=1 " +
            "-cp \"$jar\" tlc2.TLC -nowarning -workers 1 -cleanup -metadir \"$metaDir\" BSPlaymatUI.tla 2>&1"
        val mark = kotlin.time.TimeSource.Monotonic.markNow()
        val out = TlaChoiceEngine.runCommand(cmd)
        val elapsedMs = mark.elapsedNow().inWholeMilliseconds

        assertTrue(
            out.contains("Model checking completed. No error has been found."),
            "BSPlaymatUI モデル検査に失敗:\n$out"
        )
        val summary = out.lines().filter {
            it.contains("states generated") || it.contains("Model checking completed") || it.contains("The depth of the complete state graph")
        }.joinToString(" | ")
        println("✓ BSPlaymatUI TLC モデル検査完了 (${elapsedMs}ms): $summary")
    }
}
