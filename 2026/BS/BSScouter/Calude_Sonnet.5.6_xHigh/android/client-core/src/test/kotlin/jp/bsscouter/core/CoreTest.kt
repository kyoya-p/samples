// 🤖[AI 生成 (Claude)]
package jp.bsscouter.core

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class CoreTest {
    private val sample = """
        {"seq":3,"width":540,"height":960,"need_hires":true,"suggested_interval_ms":200,
         "timing":{"total_ms":24.5},
         "cards":[{"index":1,"track_id":7,"quad":[[0.1,0.2],[0.3,0.2],[0.3,0.4],[0.1,0.4]],
                   "card_no":"BS72-053","confidence":0.37,"status":"tentative"},
                  {"index":2,"track_id":8,"quad":[[0,0],[1,0],[1,1],[0,1]],
                   "card_no":null,"confidence":0,"status":"unknown"}]}
    """

    @Test
    fun parsesServerResponse() {
        val result = parseFrameResult(sample)
        assertEquals(2, result.cards.size)
        assertEquals("1 BS72-053?", result.cards[0].label)
        assertNull(result.cards[1].cardNo)
        assertEquals("2 ?", result.cards[1].label)
        assertTrue(result.needHires)
        assertEquals(200, result.suggestedIntervalMs)
    }

    @Test
    fun pacerFollowsServerSuggestionBatteryAndHeat() {
        val pacer = FramePacer()
        assertTrue(pacer.tryAcquire(1_000))
        assertFalse(pacer.tryAcquire(1_050))
        assertTrue(pacer.tryAcquire(1_100))
        pacer.serverSuggestedMs = 200
        assertEquals(200, pacer.intervalMs())
        pacer.batteryPercent = 10
        assertEquals(500, pacer.intervalMs())
        pacer.charging = true
        assertEquals(200, pacer.intervalMs())
        pacer.powerSave = false
        assertEquals(100, pacer.intervalMs())
        pacer.thermal = Thermal.CRITICAL // 発熱は省電力設定に関係なく守る
        assertEquals(2000, pacer.intervalMs())
    }

    @Test
    fun rejectsBadSettings() {
        assertFailsWith<IllegalArgumentException> { ScoutClient("ftp://x", "", "cam") }
        assertFailsWith<IllegalArgumentException> { ScoutClient("http://x", "", "../cam") }
        assertFailsWith<IllegalArgumentException> { ScoutClient("https://x", "", "cam", "12:34") }
        assertEquals("AB".repeat(32), normalizeFingerprint("ab:".repeat(31) + "ab"))
    }
}
