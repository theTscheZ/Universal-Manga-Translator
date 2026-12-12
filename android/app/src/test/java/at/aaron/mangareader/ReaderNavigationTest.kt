package at.aaron.mangareader

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ReaderNavigationTest {
    @Test fun readingContinuesAcrossChapterBoundaries() {
        assertEquals(ReadingOrder.Position(1, 0), ReadingOrder.next(ReadingOrder.Position(0, 17), 18, 3, true))
        assertEquals(ReadingOrder.Position(0, Int.MAX_VALUE), ReadingOrder.next(ReadingOrder.Position(1, 0), 12, 3, false))
    }
    @Test fun offlineCollectionDoesNotWrap() {
        assertNull(ReadingOrder.next(ReadingOrder.Position(0, 0), 18, 3, false))
        assertNull(ReadingOrder.next(ReadingOrder.Position(2, 17), 18, 3, true))
    }
}
