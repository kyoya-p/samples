package bstools.tla

import kotlinx.cinterop.*
import platform.posix.*

@OptIn(ExperimentalForeignApi::class)
internal actual fun platformRunCommand(command: String): String {
    val pipe = popen(command, "r") ?: throw TlaException("プロセスを起動できません: $command")
    val sb = StringBuilder()
    memScoped {
        val buf = allocArray<ByteVar>(8192)
        while (fgets(buf, 8192, pipe) != null) sb.append(buf.toKString())
    }
    pclose(pipe)
    return sb.toString()
}

internal actual fun platformMkdir(path: String) {
    mkdir(path, 0x1EDu)
}

internal actual fun platformNullRedirect(): String = "2>/dev/null"

internal actual fun platformTlcCommand(
    workDir: String,
    javaCommand: String,
    jar: String,
    metaDir: String,
    spec: String
): String =
    "cd \"$workDir\" && \"$javaCommand\" -Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8 -Dstderr.encoding=UTF-8 " +
        "-XX:+UseSerialGC -XX:TieredStopAtLevel=1 -Xss16m -cp \"$jar\" tlc2.TLC " +
        "-nowarning -workers 1 -cleanup -metadir \"$metaDir\" $spec.tla 2>&1"

@OptIn(ExperimentalForeignApi::class)
internal actual fun platformTempBase(): String =
    getenv("TMPDIR")?.toKString()?.takeIf { it.isNotBlank() } ?: "/tmp"
