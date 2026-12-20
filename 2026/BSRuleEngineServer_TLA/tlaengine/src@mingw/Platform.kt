package bstools.tla

import kotlinx.cinterop.*
import platform.posix.*

@OptIn(ExperimentalForeignApi::class)
internal actual fun platformRunCommand(command: String): String {
    val pipe = _popen("\"$command\"", "r") ?: throw TlaException("プロセスを起動できません: $command")
    val sb = StringBuilder()
    memScoped {
        val buf = allocArray<ByteVar>(8192)
        while (fgets(buf, 8192, pipe) != null) sb.append(buf.toKString())
    }
    _pclose(pipe)
    return sb.toString()
}

internal actual fun platformMkdir(path: String) {
    mkdir(path)
}

internal actual fun platformNullRedirect(): String = "2>NUL"

internal actual fun platformTlcCommand(
    workDir: String,
    javaCommand: String,
    jar: String,
    metaDir: String,
    spec: String
): String =
    "cd /d \"$workDir\" && \"$javaCommand\" -Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8 -Dstderr.encoding=UTF-8 " +
        "-XX:+UseSerialGC -XX:TieredStopAtLevel=1 -Xss16m -cp \"$jar\" tlc2.TLC " +
        "-nowarning -workers 1 -cleanup -metadir \"$metaDir\" $spec.tla 2>&1"

@OptIn(ExperimentalForeignApi::class)
internal actual fun platformTempBase(): String =
    (getenv("TEMP")?.toKString()?.takeIf { it.isNotBlank() }
        ?: getenv("TMP")?.toKString()?.takeIf { it.isNotBlank() }
        ?: ".").replace('/', '\\')
