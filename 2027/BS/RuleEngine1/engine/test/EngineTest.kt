// 🤖 AI 生成: 評価ライブラリの単体テスト (公式評価器との突き合わせは mise run test 側)
import engine.BoolV
import engine.EvalError
import engine.IntV
import engine.Json
import engine.ListV
import engine.Rules
import engine.StrV
import engine.TupV
import engine.cmp
import engine.fromJson
import engine.makeMap
import engine.makeRec
import engine.makeSet
import engine.show
import engine.toJson
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

class EngineTest {
    private fun i(n: Int) = IntV(n.toLong())

    @Test
    fun jsonRoundTrip() {
        val text = """{"a":[1,-2,3.5,true,false,null],"b":{"c":"x\"y\\z\n力","d":[]},"e":12345678901234567890}"""
        val v = Json.parse(text) as Map<*, *>
        assertEquals(listOf(1L, -2L, 3.5, true, false, null), v["a"])
        assertEquals("x\"y\\z\n力", (v["b"] as Map<*, *>)["c"])
        assertTrue(v["e"] is Double)
        val again = Json.parse(Json.stringify(v)) as Map<*, *>
        assertEquals(v["a"], again["a"])
        assertEquals(v["b"], again["b"])
        assertEquals("\u00e9A", Json.parse("\"\\u00e9\\u0041\""))
    }

    @Test
    fun jsonErrors() {
        for (bad in listOf("", "{", "[1,]", "{\"a\" 1}", "tru", "\"abc", "1 2", "{\"a\":1,}")) {
            assertFailsWith<Exception>(bad) { Json.parse(bad) }
        }
    }

    @Test
    fun setsAreCanonical() {
        val a = makeSet(listOf(i(3), i(1), i(2), i(1)))
        val b = makeSet(listOf(i(2), i(3), i(1)))
        assertEquals(0, cmp(a, b))
        assertEquals("Set(1, 2, 3)", show(a))
        val nested = makeSet(listOf(makeSet(listOf(i(2), i(1))), makeSet(listOf(i(1), i(2)))))
        assertEquals("Set(Set(1, 2))", show(nested))
    }

    @Test
    fun mapsAndRecords() {
        val m = makeMap(listOf(i(2), i(1), i(2)), listOf(StrV("a"), StrV("b"), StrV("c")))
        assertEquals("Map(1 -> \"b\", 2 -> \"c\")", show(m))
        val r1 = makeRec(listOf("b", "a"), listOf(i(1), i(2)))
        val r2 = makeRec(listOf("a", "b"), listOf(i(2), i(1)))
        assertEquals(0, cmp(r1, r2))
        assertEquals("{ a: 2, b: 1 }", show(r1))
    }

    @Test
    fun codecRoundTrip() {
        val text = """{"l":[1,{"#bigint":"-7"}],"m":{"#map":[[2,"b"],[1,"a"]]},"s":{"#set":[3,1,2,1]},""" +
            """"t":{"#tup":[1,"x",true]},"v":{"tag":"Some","value":{"#tup":[]}}}"""
        val v = fromJson(Json.parse(text))
        assertEquals(
            "{ l: [1, -7], m: Map(1 -> \"a\", 2 -> \"b\"), s: Set(1, 2, 3), t: (1, \"x\", true), v: Some(()) }",
            show(v)
        )
        val back = fromJson(Json.parse(Json.stringify(toJson(v))))
        assertEquals(0, cmp(v, back))
        assertFailsWith<EvalError> { fromJson(Json.parse("1.5")) }
        assertFailsWith<EvalError> { fromJson(Json.parse("null")) }
    }

    @Test
    fun evaluatesIr() {
        // pure def inc(x) = x + 1 / pure def pick(c) = match c { A(v) => inc(v) | _ => 0 } / pure val k = inc(41)
        val ir = """{"main":"m","errors":[],"modules":[{"name":"m","declarations":[
          {"kind":"def","name":"inc","qualifier":"puredef","expr":{"kind":"lambda","params":[{"name":"x"}],
            "expr":{"kind":"app","opcode":"iadd","args":[{"kind":"name","name":"x"},{"kind":"int","value":1}]}}},
          {"kind":"def","name":"pick","qualifier":"puredef","expr":{"kind":"lambda","params":[{"name":"c"}],
            "expr":{"kind":"app","opcode":"matchVariant","args":[{"kind":"name","name":"c"},
              {"kind":"str","value":"A"},{"kind":"lambda","params":[{"name":"v"}],
                "expr":{"kind":"app","opcode":"inc","args":[{"kind":"name","name":"v"}]}},
              {"kind":"str","value":"_"},{"kind":"lambda","params":[{"name":"u"}],"expr":{"kind":"int","value":0}}]}}},
          {"kind":"def","name":"k","qualifier":"pureval","expr":{"kind":"app","opcode":"inc","args":[{"kind":"int","value":41}]}},
          {"kind":"def","name":"lazy","qualifier":"puredef","expr":{"kind":"lambda","params":[{"name":"x"}],
            "expr":{"kind":"let","opdef":{"kind":"def","name":"boom","qualifier":"val",
                "expr":{"kind":"app","opcode":"idiv","args":[{"kind":"int","value":1},{"kind":"int","value":0}]}},
              "expr":{"kind":"app","opcode":"ite","args":[
                {"kind":"app","opcode":"igte","args":[{"kind":"name","name":"x"},{"kind":"int","value":0}]},
                {"kind":"name","name":"x"},{"kind":"name","name":"boom"}]}}}},
          {"kind":"def","name":"step","qualifier":"action","expr":{"kind":"bool","value":true}}
        ]}]}"""
        val rules = Rules(Json.parse(ir))
        assertEquals("m", rules.main)
        assertEquals("42", show(rules.call("k", emptyList())))
        assertEquals("8", show(rules.call("inc", listOf(i(7)))))
        assertEquals("6", show(rules.call("pick", listOf(fromJson(Json.parse("""{"tag":"A","value":5}"""))))))
        assertEquals("0", show(rules.call("pick", listOf(fromJson(Json.parse("""{"tag":"B","value":5}"""))))))
        assertEquals("3", show(rules.call("lazy", listOf(i(3)))))
        assertFailsWith<EvalError> { rules.call("lazy", listOf(i(-1))) }
        assertFailsWith<EvalError> { rules.call("step", emptyList()) }
        assertFailsWith<EvalError> { rules.call("none", emptyList()) }
        assertFailsWith<EvalError> { rules.call("inc", listOf(IntV(Long.MAX_VALUE))) }
        assertEquals(1, rules.arity("inc"))
        assertTrue(rules.has("pick") && !rules.has("nope"))
        assertEquals(0, cmp(TupV(listOf(BoolV.T)), TupV(listOf(BoolV.T))))
        assertTrue(cmp(ListV(listOf(i(1))), ListV(listOf(i(1), i(0)))) < 0)
    }
}
