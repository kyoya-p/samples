package bstools.tla

internal expect fun platformRunCommand(command: String): String
internal expect fun platformMkdir(path: String)
internal expect fun platformNullRedirect(): String
internal expect fun platformTlcCommand(workDir: String, javaCommand: String, jar: String, metaDir: String, spec: String): String
internal expect fun platformTempBase(): String
