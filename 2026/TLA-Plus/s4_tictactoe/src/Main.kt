// AI: tla2tools (FastTool) で TicTacToe.tla (3x3 2次元配列) を直接評価する対話型 CLI
import tla2sany.semantic.OpDefNode
import tlc2.tool.TLCState
import tlc2.tool.impl.FastTool
import tlc2.util.Context
import tlc2.value.impl.FcnRcdValue
import tlc2.value.impl.IntValue
import tlc2.value.impl.StringValue
import tlc2.value.impl.TupleValue
import util.ToolIO

class TlaTicTacToe(specFile: String = "TicTacToe", configFile: String = "TicTacToe") {
    private val tool: FastTool
    private val statusExpr: OpDefNode

    var state: TLCState
        private set

    init {
        ToolIO.setMode(ToolIO.TOOL)
        tool = FastTool(specFile, configFile)
        statusExpr = tool.specProcessor.rootModule.opDefs.firstOrNull { it.name.toString() == "CurrentStatus" }
            ?: error("CurrentStatus operator not found in $specFile.tla")
        state = initState()
    }

    private fun initState(): TLCState {
        val inits = tool.initStates
        require(inits.size() > 0) { "Init produced no states" }
        return inits.elementAt(0)
    }

    fun reset() {
        state = initState()
    }

    private fun seqAt(v: Any, idx: Int): Any = when (v) {
        is FcnRcdValue -> v.select(IntValue.gen(idx))
        is TupleValue -> v.elems[idx - 1]
        else -> error("Unexpected sequence value: ${v.javaClass.name}")
    }

    fun board(s: TLCState = state): List<String> {
        val rows = s.lookup("board")
        return (1..3).flatMap { r ->
            val row = seqAt(rows, r)
            (1..3).map { c -> (seqAt(row, c) as StringValue).`val`.toString() }
        }
    }

    fun turn(s: TLCState = state): String =
        (s.lookup("turn") as StringValue).`val`.toString()

    fun status(s: TLCState = state): String {
        val v = tool.eval(statusExpr.body, Context.Empty, s)
        return (v as StringValue).`val`.toString()
    }

    /** TLA+ の Next アクションから到達可能な次状態を算出し、着手マス (1..9) -> 次状態 のマップを返す */
    fun choices(s: TLCState = state): Map<Int, TLCState> {
        val cur = board(s)
        val result = linkedMapOf<Int, TLCState>()
        for (action in tool.actions) {
            val nexts = tool.getNextStates(action, s)
            for (i in 0 until nexts.size()) {
                val ns = nexts.elementAt(i)
                val nextBoard = board(ns)
                val diff = (0 until 9).filter { cur[it] != nextBoard[it] }
                if (diff.size == 1) {
                    result[diff[0] + 1] = ns
                }
            }
        }
        return result.toSortedMap()
    }

    fun move(cell: Int): Boolean {
        val next = choices()[cell] ?: return false
        state = next
        return true
    }

    fun formatStatus(): String {
        val b = board()
        val st = status()
        val t = turn()
        val ch = choices().keys.toList()
        val grid = (0 until 3).joinToString("\n---+---+---\n") { r ->
            (0 until 3).joinToString(" | ") { c ->
                val idx = r * 3 + c
                if (b[idx] == "_") "${idx + 1}" else b[idx]
            }.let { " $it " }
        }
        val choicesText = if (ch.isEmpty()) "なし (終局)" else ch.joinToString(", ")
        return buildString {
            appendLine("=== TicTacToe (TLA+) ===")
            appendLine(grid)
            appendLine("状態  : $st (手番: $t)")
            append("選択肢: $choicesText")
        }
    }
}

fun main(args: Array<String>) {
    val game = TlaTicTacToe()

    fun handleCommand(raw: String): Boolean {
        val cmd = raw.trim().lowercase()
        when {
            cmd.isEmpty() -> return true
            cmd == "s" || cmd == "status" -> println(game.formatStatus())
            cmd == "r" || cmd == "reset" -> {
                game.reset()
                println("初期状態にリセットしました。")
                println(game.formatStatus())
            }
            cmd == "q" || cmd == "quit" || cmd == "exit" -> return false
            cmd.toIntOrNull() != null -> {
                val cell = cmd.toInt()
                if (game.move(cell)) {
                    println(game.formatStatus())
                } else {
                    println("無効な手です: $cell (選択可能: ${game.choices().keys.joinToString(", ")})")
                }
            }
            else -> println("コマンド: s(status) / 1..9(着手) / r(reset) / q(quit)")
        }
        return true
    }

    if (args.isNotEmpty()) {
        for (arg in args) {
            if (!handleCommand(arg)) return
        }
        return
    }

    println("コマンド入力: s (status) / 1..9 (着手) / r (reset) / q (quit)")
    while (true) {
        print("> ")
        val line = readlnOrNull() ?: break
        if (!handleCommand(line)) break
    }
}
