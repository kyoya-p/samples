// 🤖 AI 生成: サーバーの入口 (serve: 対戦サーバー・PC 同士の自動進行の表示・デッキ検討の画面 / train: 学習 / duel: モデル同士の対戦 / deck: デッキの集計 /
//             check: 公式評価器との突き合わせ)
@file:OptIn(ExperimentalForeignApi::class)

import kotlinx.cinterop.ExperimentalForeignApi
import kotlin.system.exitProcess

private fun usage(): Nothing {
    println(
        """
        usage:
          server serve --rules <rules.json> --web <dir> --app <dir> [--params <params.json>] [--port 8120] [--ai-ms 700]
                       [--depth 1] [--worlds 8] [--mode play|watch] [--next-ms 5000] [--deck <deck.json>] [--exit-after <秒>]
                       --mode watch は PC 同士の自動進行の表示 (操作は受け付けない。決着の --next-ms ミリ秒後に次の対戦を始める)
                       ルールが evaluationOnly = true を定義している時は、--mode play (既定) では起動しない
          server serve --deck <deck.json> --web <dir> --app <dir> [--port 8120] [--exit-after <秒>]
                       --rules が無い時は、デッキ検討の画面だけを出す (対戦なし)。--exit-after は検査用 (指定した秒数で終了)
          server train --rules <rules.json> --out <params.json> [--model set|linear] [--games 3000] [--generations 6]
                       [--window 3 (linear は 1)] [--seed 1] [--check-games 400]
                       set のみ: [--hidden 12] [--hidden2 16] [--pool sum|sum+max] [--epochs 200] [--patience 10]
                                 [--batch 64] [--per-game 16] [--rate 0.002] [--decay 0.003]
                       学習に使える局面が 1 つも無い時 (手が無い進行など) は、パラメータなし (kind = none) を書き出す
                       同じ指定を 2 回書いた時は、後のものが使われる (serve / duel / deck も同じ)
          server duel --rules <rules.json> --a <params.json|none> --b <params.json|none> [--games 400] [--seed 1]
                      [--a-depth 1] [--b-depth 1] [--worlds 8]
          server deck --rules <deck.json> [--hand <最初の手札の枚数>]
          depth: 何手先まで見るか (1 = 選んだ直後の局面を評価)。worlds: 2 手以上の時、見えない部分の並べ直しを試す数
          none: パラメータなし (決着する局面だけ見分ける)
          server check <rules.json> <traces-dir>
          server selftest
        """.trimIndent()
    )
    exitProcess(2)
}

private fun options(args: List<String>): Map<String, String> {
    val out = HashMap<String, String>()
    var i = 0
    while (i < args.size) {
        if (!args[i].startsWith("--") || i + 1 >= args.size) usage()
        out[args[i].substring(2)] = args[i + 1]
        i += 2
    }
    return out
}

private fun serve(o: Map<String, String>): Int {
    val rulesPath = o["rules"]
    val deckPath = o["deck"]
    if (rulesPath == null && deckPath == null) usage()
    val search = SearchOptions((o["depth"] ?: "1").toInt(), (o["worlds"] ?: "8").toInt())
    val mode = o["mode"] ?: "play"
    if (mode != "play" && mode != "watch") usage()
    var host: RuleHost? = null
    var model: Model? = null
    var game: Game? = null
    if (rulesPath != null) {
        val h = loadRules(rulesPath)
        if (mode == "play" && h.evaluationOnly) {
            say("error: このルールは評価専用 (evaluationOnly = true)。人が操作する対戦 (--mode play) では起動しない。--mode watch を指定する")
            return 2
        }
        val paramsPath = o["params"]
        val m = if (paramsPath == null) null else loadModel(paramsPath, h)
        println("rule: ${h.name}  params: " + (m?.summary() ?: "none"))
        println("search: depth=${search.depth} worlds=${search.worlds}")
        println("mode: $mode")
        val g = Game(h, m, (o["ai-ms"] ?: "700").toInt(), search, mode == "watch", (o["next-ms"] ?: "5000").toInt())
        g.newGame(null)
        host = h
        model = m
        game = g
    }
    var deck: String? = null
    if (deckPath != null) {
        val d = readDeck(deckPath, null)
        say("deck: ${d.title} (${d.size} 枚)")
        deck = deckJson(d)
    }
    val opt = ServerOptions(
        (o["port"] ?: "8120").toInt(), o["web"] ?: usage(), o["app"] ?: usage(),
        // ルールが無い時の最初のページは、デッキ検討の画面
        if (rulesPath == null) "/deck.html" else "/index.html",
        o["exit-after"]?.toInt()
    )
    return Server(opt, host, model, game, search, deck).run()
}

private fun show(r: DuelResult): String = "wins=${r.wins}/${r.games} losses=${r.losses} draws=${r.draws}"

private fun trainCommand(o: Map<String, String>): Int {
    val host = loadRules(o["rules"] ?: usage())
    val out = o["out"] ?: usage()
    val seed = (o["seed"] ?: "1").toLong()
    val checkGames = (o["check-games"] ?: "400").toInt()
    val games = (o["games"] ?: "3000").toInt()
    val generations = (o["generations"] ?: "6").toInt()
    val kind = o["model"] ?: "set"
    val window = (o["window"] ?: if (kind == "set") "3" else "1").toInt()
    val pool = o["pool"] ?: "sum"
    if (pool != "sum" && pool != "sum+max") usage()
    // 学習前 = パラメータなし (決着する手だけ見分け、他は同点で無作為)
    val before = duel(host, null, false, null, true, checkGames, seed + 1)
    val trained = when (kind) {
        "set" -> train(
            host,
            SetLearner(
                host, (o["hidden"] ?: "12").toInt(), (o["hidden2"] ?: "16").toInt(), pool == "sum+max",
                (o["epochs"] ?: "200").toInt(), (o["patience"] ?: "10").toInt(), (o["batch"] ?: "64").toInt(), (o["per-game"] ?: "16").toInt(),
                (o["rate"] ?: "0.002").toDouble(), (o["decay"] ?: "0.003").toDouble()
            ),
            games, generations, window, seed
        ) { println(it) }
        "linear" -> train(host, LinearLearner(host), games, generations, window, seed) { println(it) }
        else -> usage()
    }
    val after = duel(host, trained, false, null, true, checkGames, seed + 1)
    val head = duel(host, trained, false, null, false, checkGames, seed + 2)
    fun record(r: DuelResult) = linkedMapOf<String, Any?>(
        "games" to r.games.toLong(), "wins" to r.wins.toLong(),
        "losses" to r.losses.toLong(), "draws" to r.draws.toLong()
    )
    val meta = LinkedHashMap<String, Any?>(trained.meta)
    meta["vsRandom"] = record(after)
    meta["vsUntrained"] = record(head)
    val model = trained.withMeta(meta)
    if (model is NoneModel) {
        println("train: 学習に使える局面 (手を選んだ後も対戦が続く局面) が 0 件。パラメータなし (kind = none) として書き出す")
    }
    println("model: ${model.kind}")
    println("untrained vs random:  " + show(before))
    println("trained vs random:    " + show(after))
    println("trained vs untrained: " + show(head))
    if (!saveModel(out, model)) {
        println("error: cannot write $out")
        return 1
    }
    println("saved: $out")
    return 0
}

private fun duelCommand(o: Map<String, String>): Int {
    val host = loadRules(o["rules"] ?: usage())
    fun load(path: String): Model? = if (path == "none") null else loadModel(path, host)
    val a = load(o["a"] ?: usage())
    val b = load(o["b"] ?: usage())
    val worlds = (o["worlds"] ?: "8").toInt()
    val aSearch = SearchOptions((o["a-depth"] ?: "1").toInt(), worlds)
    val bSearch = SearchOptions((o["b-depth"] ?: "1").toInt(), worlds)
    val r = duel(
        host, a, false, b, false, (o["games"] ?: "400").toInt(), (o["seed"] ?: "1").toLong(), aSearch, bSearch
    )
    val depths = if (aSearch.depth > 1 || bSearch.depth > 1) {
        " [a depth=${aSearch.depth} b depth=${bSearch.depth} worlds=$worlds]"
    } else ""
    println("duel a(${a?.kind ?: "none"}) vs b(${b?.kind ?: "none"})$depths: a " + show(r))
    return 0
}

private fun selfTest(): Int {
    val worst = gradientCheck(1)
    val ok = worst < 1e-4
    println("selftest gradient: worst=$worst " + (if (ok) "ok" else "NG"))
    val wrong = selectionCheck(1)
    println("selftest selection: " + (wrong ?: "ok"))
    return if (ok && wrong == null) 0 else 1
}

fun main(args: Array<String>) {
    platform.posix.setvbuf(platform.posix.stdout, null, platform.posix._IONBF, 0u)
    if (args.isEmpty()) usage()
    val code = try {
        when (args[0]) {
            "serve" -> serve(options(args.drop(1)))
            "train" -> trainCommand(options(args.drop(1)))
            "duel" -> duelCommand(options(args.drop(1)))
            "deck" -> {
                val o = options(args.drop(1))
                deckCommand(o["rules"] ?: usage(), o["hand"]?.toInt())
            }
            "check" -> {
                if (args.size != 3) usage()
                if (runCheck(args[1], args[2]) == 0) 0 else 1
            }
            "selftest" -> selfTest()
            else -> usage()
        }
    } catch (e: Exception) {
        say("error: ${e.message}")
        1
    }
    exitProcess(code)
}
