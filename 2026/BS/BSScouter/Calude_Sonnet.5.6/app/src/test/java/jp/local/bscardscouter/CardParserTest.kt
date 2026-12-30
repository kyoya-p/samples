// 🤖 AI 生成
package jp.local.bscardscouter

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CardParserTest {
    @Test
    fun realCardNumberFormats() {
        listOf(
            "BS22-X08", "BS51-RV008", "BSC51-CP01", "BSC46-CX04", "SD58-012", "PB05-D01",
            "P19-22", "26RCB01-042", "26RBS02-X04", "RP26-04", "RPX26-01", "PX26-02",
        ).forEach { assertEquals(it, CardParser.parseCardNo("Card number: $it.")) }
    }

    @Test
    fun fullWidthAndLowerCaseNormalized() {
        assertEquals("BS77-001", CardParser.parseCardNo("ｂｓ７７－００１"))
    }

    @Test
    fun letterShapeErrorsIn26RSeriesAreCorrected() {
        assertEquals("26RBS01-039", CardParser.parseCardNo("26P8S01-039"))
        assertEquals("26RSD03-002", CardParser.parseCardNo("264SD03-002"))
        assertEquals("BS72-084", CardParser.parseCardNo("R-8572-084"))
        assertEquals("BS72-CX03", CardParser.parseCardNo("BS72 CX03"))
        assertNull(CardParser.parseCardNo("BANDAI 2025 MADE IN JAPAN"))
    }

    @Test
    fun unreadable() {
        assertNull(CardParser.parseCardNo("NONE"))
        assertNull(CardParser.parseCardNo("XBS77-0011"))
    }
}
