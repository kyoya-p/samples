// 🤖 AI 生成
package jp.local.bscardscouter

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class CardTrackerTest {
    private fun quad(x: Float, y: Float = 0.1f) = CardQuad(
        listOf(CardPoint(x, y), CardPoint(x + 0.2f, y), CardPoint(x + 0.2f, y + 0.3f), CardPoint(x, y + 0.3f))
    )

    @Test
    fun numberFollowsMovingCard() {
        val tracker = CardTracker()
        val id = tracker.update(listOf(quad(0.1f))).single().id
        tracker.setCardNo(id, "BS72-063")
        val moved = tracker.update(listOf(quad(0.15f))).single()
        assertEquals("BS72-063", moved.cardNo)
        assertEquals(id, moved.id)
    }

    @Test
    fun unreadFirstThenOldest() {
        val tracker = CardTracker()
        val quads = listOf(quad(0.1f), quad(0.6f))
        val (first, second) = tracker.update(quads).map { it.id }
        assertEquals(first, tracker.pick(quads)!!.first)
        tracker.setCardNo(first, null)
        assertEquals(second, tracker.pick(quads)!!.first)
        tracker.setCardNo(second, "BS72-084")
        assertEquals(first, tracker.pick(quads)!!.first)
    }

    @Test
    fun failedRereadKeepsNumber() {
        val tracker = CardTracker()
        val id = tracker.update(listOf(quad(0.1f))).single().id
        tracker.setCardNo(id, "BS72-084")
        assertEquals("BS72-084", tracker.setCardNo(id, null).single().cardNo)
    }

    @Test
    fun removedAfterMissedFrames() {
        val tracker = CardTracker()
        tracker.update(listOf(quad(0.1f)))
        repeat(5) { assertEquals(1, tracker.update(emptyList()).size) }
        assertEquals(0, tracker.update(emptyList()).size)
        assertNull(tracker.pick(listOf(quad(0.1f))))
    }
}
